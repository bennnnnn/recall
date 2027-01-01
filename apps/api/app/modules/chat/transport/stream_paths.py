"""How a turn's reply text is produced: an instant reply, the tool loop, the model stream.

``stream_pipeline.stream_and_finalize`` picks the paths for a turn and
finalizes the text they produce. A turn the tool loop leaves alone offers the reply's
own model call ``web_search`` (``tool_loop.reply_calls``): a call runs, and a second
model call writes the answer from its results.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import aclosing, suppress
from dataclasses import dataclass, field
from typing import Any

from redis.asyncio import Redis

from app.core.aio import settled_result
from app.core.config import Settings
from app.core.spend_counter import spend_pause_reason
from app.gateways.litellm_gateway import ModelUnavailableError
from app.gateways.stream_signals import CONTENT_FILTER
from app.models.orm import User
from app.modules.chat import tool_loop
from app.modules.chat.control_tokens import until_control_run
from app.modules.chat.decision.turn_decision import drop_read, stop_query_read
from app.modules.chat.decision.turn_lane import stem_reply
from app.modules.chat.emoji_placement import reply_takes_no_emoji
from app.modules.chat.flat_refusal import is_flat_refusal
from app.modules.chat.name_use import name_to_spare
from app.modules.chat.prompt.prompt_inject import inject_before_last_user, with_note_in_user_line
from app.modules.chat.prompt.prompt_leaks import reply_quotes_the_prompt
from app.modules.chat.prompt.prompt_recital import RECITAL_LINES, PromptRecital
from app.modules.chat.prompt_constants.grounding import DENIAL_RETRY_NOTE
from app.modules.chat.prompt_constants.voice import VOICE_TURN_NOTE
from app.modules.chat.related.model_prompts import QuestionStream, with_question_prefix
from app.modules.chat.reply_language import line_language
from app.modules.chat.tool_loop import live_denial, reply_calls
from app.modules.chat.tool_loop.rounds import ToolRoundsOutcome
from app.modules.chat.tool_loop.source_request import read_requested_sources
from app.modules.chat.tool_verified import with_tool_verified
from app.modules.chat.transport.stream_accum import StreamAccum
from app.modules.chat.transport.stream_events import clear_task_cancellation
from app.modules.chat.transport.stream_health import (
    ProbeGate,
    ReplyHealth,
    StemHostsGate,
    probe_gate,
    stem_hosts_gate,
)
from app.modules.chat.transport.stream_status import (
    StreamReasoningFn,
    StreamStatusFn,
    thinking_status,
)
from app.modules.chat.turn_deps import ChatTurnDeps
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep import StreamContext, await_user_message_persist
from app.modules.chat.turn_sources import add_search_hits, searched
from app.modules.chat.worked.worked_stream import ReplyFilter
from app.modules.chat.worked.worked_turn import without_worked_contract
from app.modules.memory.switch import memory_switch_on
from app.services.prompt_safety import holds_earlier_chats

logger = logging.getLogger(__name__)

_STOP_CLOSE_TIMEOUT_SECONDS = 2.0


async def _close_stopped_stream(close: Callable[[], Any]) -> None:
    """Close a stopped stream, bounded: a socket that will not close never holds the save."""
    with suppress(Exception, asyncio.CancelledError):
        await asyncio.wait_for(close(), _STOP_CLOSE_TIMEOUT_SECONDS)


# Provider finish_reason values that mean the reply stopped short of a
# complete answer. "stop" is a normal end; these are not.
_INCOMPLETE_FINISH_REASONS = frozenset({"length", "max_tokens", "content_filter"})


async def run_instant_reply_path(
    ctx: StreamContext,
    *,
    should_cancel: Callable[[], bool] | None,
    accum: StreamAccum,
) -> AsyncIterator[str]:
    if not (should_cancel and should_cancel()):
        if ctx.instant_reply is None:
            return
        if ctx.figure is None and ctx.reply_picture is None:
            # No model call writes this reply and no picture waits for the read.
            drop_read(ctx.live_read)
        else:
            stop_query_read(ctx.live_read)  # Nothing searches with its query either way.
        await await_user_message_persist(ctx)
        if ctx.timing is not None:
            ctx.timing.mark_first_token()
        accum.parts.append(ctx.instant_reply)
        accum.shown.append(ctx.instant_reply)
        yield ctx.instant_reply
    else:
        accum.mark_user_stop()


@dataclass(frozen=True)
class _LoopGate:
    """What the tool-loop gate reads about a turn: its words, and what already answered it."""

    content: str
    lightweight: bool
    has_instant_reply: bool
    has_verified_math: bool
    has_search_sources: bool
    # Tools the turn's pre-work already ran without an answer.
    skip_tools: frozenset[str] = frozenset()

    @classmethod
    def of(cls, ctx: StreamContext) -> _LoopGate:
        return cls(
            content=ctx.user_message_content if isinstance(ctx.user_message_content, str) else "",
            lightweight=bool(ctx.lightweight_turn),
            has_instant_reply=ctx.instant_reply is not None,
            has_verified_math=ctx.verified_subject is not None,
            has_search_sources=searched(ctx),
            skip_tools=tool_loop.spent_tools(
                solve_timed_out=getattr(ctx, "solve_timed_out", False) is True
                or getattr(ctx, "solve_set_aside", False) is True,
                photo_missed=getattr(ctx, "photo_missed", False) is True,
                picture_declined=getattr(ctx, "picture_declined", False) is True,
            ),
        )

    def needs_loop(self, settings: Settings, user: User | None) -> bool:
        return tool_loop.turn_needs_tool_loop(
            self.content,
            lightweight=self.lightweight,
            has_instant_reply=self.has_instant_reply,
            has_verified_math=self.has_verified_math,
            settings=settings,
            user=user,
            skip_tools=self.skip_tools,
        )

    def reply_tools(
        self, settings: Settings, prompt: list[dict[str, Any]], user: User | None
    ) -> list[dict[str, Any]]:
        """The tools the reply's model call may use, when the tool loop leaves the turn."""
        return reply_calls.reply_tools(
            settings,
            reply_calls.ReplyTurn(
                content=self.content,
                lightweight=self.lightweight,
                has_instant_reply=self.has_instant_reply,
                has_verified_math=self.has_verified_math,
                has_search_sources=self.has_search_sources,
                may_recall=memory_switch_on(user) and not holds_earlier_chats(prompt),
            ),
        )


def _apply_tool_rounds(ctx: StreamContext, rounds: ToolRoundsOutcome) -> None:
    """What the tool rounds found becomes the turn's: the messages the stream reads,
    a verified block, a terminal picture, search sources the prompt path lacked."""
    ctx.prompt_messages, tool_verified, terminal_image, tool_search_hits = rounds
    if tool_verified is not None:
        question = ctx.user_message_content or ""
        locale = ctx.user.locale if ctx.user is not None else None
        ctx.verified_subject = with_tool_verified(
            ctx.verified_subject, tool_verified, question, locale
        )
        if ctx.worked is not None and ctx.verified_subject is not None:
            # A tool checked the answer: the reply copies it, as any verified reply does.
            ctx.prompt_messages, ctx.worked = without_worked_contract(ctx.prompt_messages), None
    if terminal_image is not None:
        ctx.terminal_image_message_id = terminal_image.message_id
        ctx.terminal_image_content = terminal_image.final_content
        ctx.terminal_image_model = terminal_image.resolved_model
    add_search_hits(ctx, tool_search_hits)


async def _tool_spend_blocked(
    deps: ChatTurnDeps, redis: Redis, settings: Settings, ctx: StreamContext
) -> bool:
    """At the day's cap, or with the spend unreadable (Redis down), the turn answers without
    tools: it was admitted, so an outage here is no reason to fail it."""
    reason = await spend_pause_reason(deps.quota.global_spend_exceeded, redis, settings)
    if reason is not None:
        logger.warning(
            "skipping MCP tool loop: %s user_id=%s chat_id=%s", reason, ctx.user_id, ctx.chat_id
        )
    return reason is not None


async def run_tool_loop_path(
    deps: ChatTurnDeps,
    redis: Redis,
    settings: Settings,
    ctx: StreamContext,
    *,
    usage: dict[str, int],
    on_status: StreamStatusFn | None,
    should_cancel: Callable[[], bool] | None,
) -> None:
    if await _tool_spend_blocked(deps, redis, settings, ctx):
        stop_query_read(ctx.live_read)
        return
    if reply_calls.search_switches_on(settings):
        await read_requested_sources(
            settings, redis, ctx, on_status=on_status, should_cancel=should_cancel
        )
    gate = _LoopGate.of(ctx)
    # Whether to search is the turn's read's call, or the reply's own call's, which carries
    # ``web_search``; the selection round of a turn that loops never offers it.
    if not gate.needs_loop(settings, ctx.user):
        prompt = ctx.prompt_messages if isinstance(ctx.prompt_messages, list) else []
        ctx.reply_tools = gate.reply_tools(settings, prompt, ctx.user)
        read = None
        if reply_calls.offers_search(ctx.reply_tools):
            read = await reply_calls.search_the_live_read(
                settings, redis, ctx, on_status=on_status, should_cancel=should_cancel
            )
        # Searched or not, nothing more asks the read for a query it may still be writing.
        stop_query_read(ctx.live_read)
        # A reply that denies live facts is asked again only where the read called the
        # answer settled: with no read in time the reply held the search itself.
        if read is not None and not read.searches:
            ctx.denial_retry_tools = reply_calls.web_search_tool(settings)
        return
    # A turn that loops never searches with the read's query.
    stop_query_read(ctx.live_read)
    rounds = await tool_loop.run_tool_rounds(
        settings=settings,
        messages=ctx.prompt_messages,
        usage=usage,
        on_status=on_status,
        should_cancel=should_cancel,
        user=ctx.user,
        redis=redis,
        chat_id=ctx.chat_id,
        user_timezone=ctx.user_timezone,
        user_text=gate.content,
        user_location=ctx.search_location,
        skip_tools=gate.skip_tools,
    )
    _apply_tool_rounds(ctx, rounds)


@dataclass
class _ReplyRound:
    """One model call of the reply: the tools it carries, and what it leaves behind."""

    tools: list[dict[str, Any]]
    # Goes out before the call's first token: a break after a retracted denial. A retry
    # that went straight to its search wrote none, and its answer's call takes it on.
    lead: str = ""
    # The tool this call must make: the turn's read said its answer is live.
    require: str | None = None
    meta: dict[str, str] = field(default_factory=dict)
    calls: list[dict[str, Any]] = field(default_factory=list)
    # This call, or one before it, asked again a reply that quoted the prompt: no call of
    # this reply is asked again for a quotation once more.
    again: bool = False
    repairing_worked: bool = False
    # A provider's filter cut this call partway, or it recited the prompt: its model, then
    # every other that failed this turn (``_after_a_filter``).
    filtered: tuple[str, ...] | None = None


async def _denial_retry(
    ctx: StreamContext, tools: list[dict[str, Any]], on_status: StreamStatusFn | None
) -> _ReplyRound:
    """The call after a retracted denial. The phone takes the denial down (``retract``); a
    client that keeps it shows a break before the new answer. The call is told it can look
    public facts up. A read close to live makes it search, so its answer has results to
    give; further off it is offered the search and its model decides: a search sends words
    from the conversation to the web, so a settled read is not overruled on the reply's word
    alone. The forced call gets the note too: a provider that ignores the tool choice would
    otherwise be asked the same prompt and deny again."""
    if on_status is not None:
        await on_status("retract")
    ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, DENIAL_RETRY_NOTE)
    read = settled_result(ctx.live_read)
    forced = read is not None and read.nearly_live
    return _ReplyRound(tools=tools, lead="\n\n", require=reply_calls.REPLY_TOOL if forced else None)


async def _asked_again(
    settings: Settings,
    ctx: StreamContext,
    reply_round: _ReplyRound,
    accum: StreamAccum,
    round_from: tuple[int, int],
    retry_tools: list[dict[str, Any]],
    *,
    should_cancel: Callable[[], bool] | None,
    on_status: StreamStatusFn | None,
    malformed_worked: bool = False,
) -> tuple[_ReplyRound, list[dict[str, Any]]] | None:
    """The call to make in place of the one just written, its text taken back: "I can't
    check live scores" with no tool offered (``_denial_retry``), or a reply that quotes the
    prompt's own rules, the model's notes to itself sent as its answer
    (``prompt_leaks.quotes_the_prompt``; live, 2026-11-22: a wrong "**42,000**" over
    'The system instructions say: "Worked calculation: …"'), asked once more as it was.
    With it, the retry tools left: a denial is asked again once; a quoting reply's retry may
    still deny and be asked again (review, #2536), and is itself asked again no more."""
    written, shown_from = round_from
    if reply_round.filtered is not None:
        return await _after_a_filter(ctx, reply_round, accum, round_from, on_status), retry_tools
    if retry_tools and await live_denial.asks_again(
        settings, ctx, reply_round.calls, accum, written, should_cancel
    ):
        accum.retract(written, shown_from)
        denial = await _denial_retry(ctx, retry_tools, on_status)
        denial.again = reply_round.again
        return denial, []
    if reply_round.again or reply_round.calls or accum.was_cancelled:
        return None
    if malformed_worked:
        accum.retract(written, shown_from, restorable=False)
        ctx.prompt_messages = inject_before_last_user(
            ctx.prompt_messages,
            "Your calculation did not contain readable worked records. Rebuild it from the "
            "question's givens and requested quantity. Use the worked record format above. "
            "If the question lacks a necessary value, ask for that value.",
        )
        return _ReplyRound(tools=[], again=True, repairing_worked=True), []
    reply = "".join(accum.parts[written:])
    if is_flat_refusal(reply) and any(alias != ctx.model for alias in ctx.fallback_models):
        return await _after_a_filter(ctx, reply_round, accum, round_from, on_status), retry_tools
    if not reply_quotes_the_prompt(reply, ctx):
        return None
    logger.warning("reply quoted the prompt; asking again model=%s", ctx.model)
    accum.retract(written, shown_from)
    if on_status is not None:
        await on_status("retract")
    retry = _ReplyRound(
        tools=list(reply_round.tools), lead="\n\n", require=reply_round.require, again=True
    )
    return retry, retry_tools


async def _in_place_of_the_prompt(
    ctx: StreamContext, accum: StreamAccum, written: int, shown_from: int, hooks: _RoundHooks
) -> str:
    """The reply written again recited the prompt's rules too (``prompt_recital``): what it
    wrote is taken down for good, and one line stands in its place. The first time, only the
    text goes: "write a 150 word paragraph about recycling" was told "I can't share my
    instructions" (2026-12-28)."""
    logger.warning("reply recited the prompt; stopped model=%s", ctx.model)
    accum.retract(written, shown_from, restorable=False)
    accum.rewritten = True  # ``done`` carries the reply: a client may still show what went
    if hooks.on_status is not None:
        await hooks.on_status("retract")
    locale = ctx.user.locale if ctx.user is not None else None
    line = RECITAL_LINES[line_language(ctx.user_message_content or "", locale)]
    accum.parts.append(line)
    accum.shown.append(line)
    return line


async def _after_a_filter(
    ctx: StreamContext,
    reply_round: _ReplyRound,
    accum: StreamAccum,
    round_from: tuple[int, int],
    on_status: StreamStatusFn | None,
) -> _ReplyRound:
    """A provider's filter cut the reply partway: what it streamed is taken back and the
    turn's next model writes the reply, or the same one once more when it has none. Kept as
    it was cut, gpt-6-luna's reply was its own scratch work ("$1,800 + (5 x $309) = $3,345?
    Wait, count months: …"), cut mid-sentence where OpenAI flagged it (jordan#91, round-2
    chat test, 2026-12-06). Asked again once: a second cut keeps what it streamed. A reply
    that only refuses goes the same way (``flat_refusal``)."""
    accum.retract(*round_from)
    if on_status is not None:
        await on_status("retract")
    cut, *failed = reply_round.filtered or (ctx.model,)
    others = [alias for alias in ctx.fallback_models if alias != cut and alias not in failed]
    # A model that failed this turn is never asked again (review, #2882).
    ctx.model, ctx.fallback_models = (others[0], others[1:]) if others else (cut, [])
    logger.warning("reply cut, refused or reciting the prompt; asking again model=%s", ctx.model)
    return _ReplyRound(
        tools=list(reply_round.tools), lead="\n\n", require=reply_round.require, again=True
    )


async def _announce_composing(
    on_status: StreamStatusFn | None, ctx: StreamContext, settings: Settings
) -> None:
    """The model is writing now: a tool or search label must not linger. A reply that takes
    no emoji says so here, so the phone's draft drops them as the saved one will."""
    if on_status is None:
        return
    if reply_takes_no_emoji(ctx, settings):
        await on_status("composing", no_emoji=True)
    else:
        await on_status("composing")


def _reply_gates(
    redis: Redis, settings: Settings, ctx: StreamContext, health: ReplyHealth
) -> tuple[ProbeGate | None, StemHostsGate, bool]:
    """What the reply's calls ask before they try a model: its probe (``probe_gate``),
    whether its cheapest hosts may answer a STEM reply (``stem_hosts_gate``), and whether it
    is one (``stem_reply``). A model whose breaker is not closed answers on its usual hosts,
    the ones the breaker goes by. Whether it is STEM is read once, for every call of the
    reply: the turn's read may settle between its rounds. The gate asks at each call, so a
    rest another turn starts meanwhile moves the reply's next call to the usual hosts."""
    may_try = probe_gate(redis, settings, ctx.probe_models)
    recovering = ctx.half_open_models | ctx.cooling_models
    return may_try, stem_hosts_gate(redis, health, recovering), stem_reply(ctx, settings)


async def run_llm_token_stream(
    deps: ChatTurnDeps,
    redis: Redis,
    settings: Settings,
    ctx: StreamContext,
    *,
    usage: dict[str, int],
    should_cancel: Callable[[], bool] | None,
    outcome: TurnOutcome | None,
    on_reasoning: StreamReasoningFn | None,
    accum: StreamAccum,
    on_status: StreamStatusFn | None = None,
) -> AsyncIterator[str]:
    """The model's reply. A call it makes to its tool runs, and one more call answers."""
    requested_model = ctx.model
    health = ReplyHealth()
    may_try, stem_hosts, stem = _reply_gates(redis, settings, ctx, health)
    spare = name_to_spare(ctx.user, ctx.user_message_content or "", ctx.recent_messages or [])
    scaffold = ReplyFilter(accum, ctx.worked, spare_name=spare)
    accum.held_for_check = ctx.worked is not None
    await _announce_composing(on_status, ctx, settings)
    if ctx.timing is not None:
        # Reserve top-up and the tool loop have finished. The interval from
        # here includes gateway routing/retries, not only upstream inference.
        ctx.timing.mark_phase("gateway_request_start")
    reply_round = _ReplyRound(tools=list(ctx.reply_tools), require=ctx.reply_requires)
    retry_tools = list(ctx.denial_retry_tools)
    try:
        while True:
            written, shown_from = len(accum.parts), len(accum.shown)
            async with aclosing(
                _stream_round(
                    deps,
                    settings,
                    ctx,
                    reply_round,
                    _RoundHooks(health, may_try, on_reasoning, on_status, stem_hosts, stem),
                    usage=usage,
                    should_cancel=should_cancel,
                    accum=accum,
                    scaffold=scaffold,
                )
            ) as tokens:
                async for visible in tokens:
                    if not accum.held_for_check:
                        yield visible
            if resolved := reply_round.meta.get("model_alias"):
                ctx.model = resolved
            _finish_held_round(scaffold, accum, reply_round)
            # A denial with no tool offered, or the model's notes quoting the prompt: again.
            again = await _asked_again(
                settings, ctx, reply_round, accum, (written, shown_from), retry_tools,
                should_cancel=should_cancel, on_status=on_status,
                malformed_worked=scaffold.malformed_worked_block,
            )  # fmt: skip
            if again is not None:
                # A held "!" or "[" was the old round's, never drawn: the new round starts clean.
                scaffold = ReplyFilter(accum, ctx.worked, spare_name=spare)
                reply_round, retry_tools = again
                continue
            # Only a call that carried tools leads to another: one search a turn.
            if not (reply_round.tools and reply_round.calls) or accum.was_cancelled:
                break
            # The answer after a tool round has what it asked for (results, or earlier chats a
            # search query could draw from): it is never retracted and searched again.
            retry_tools = []
            answering = await _run_tool_calls(
                settings,
                redis,
                ctx,
                reply_round,
                accum,
                (written, shown_from),
                on_status=on_status,
                should_cancel=should_cancel,
            )
            if answering is None:
                break
            # A clean filter for the answer: the old one held nothing, or text taken back.
            scaffold = ReplyFilter(accum, ctx.worked, spare_name=spare)
            reply_round = answering
        if tail := _flush_reply(scaffold, accum, repairing_worked=reply_round.repairing_worked):
            yield tail
        finish = reply_round.meta.get("finish_reason")
        if finish in _INCOMPLETE_FINISH_REASONS and not accum.was_cancelled:
            accum.mark_truncated()
    except ModelUnavailableError:
        health.failed = True
        raise
    except asyncio.CancelledError:
        clear_task_cancellation()
        accum.mark_user_stop()
        raise
    finally:
        accum.restore_retracted()
        model = reply_round.meta.get("model_alias") or ctx.model
        await health.record(redis, model, stopped=accum.was_cancelled)
    if outcome is not None and ctx.model != requested_model:
        outcome.fallback_used = True


def _flush_reply(scaffold: ReplyFilter, accum: StreamAccum, *, repairing_worked: bool) -> str:
    if accum.was_cancelled:
        return ""
    tail = scaffold.flush()
    if tail:
        accum.shown.append(tail)
    if scaffold.malformed_worked_block or (repairing_worked and not "".join(accum.shown).strip()):
        # A failed retry has no publishable working. An independent solution may
        # still settle the calculation during finalization.
        accum.shown[:] = ["I couldn't verify the calculation from the given information."]
        accum.drawings.clear()
    return "" if accum.held_for_check else tail


def _finish_held_round(scaffold: ReplyFilter, accum: StreamAccum, reply_round: _ReplyRound) -> None:
    """Close a held block at EOF before considering a repair, even without a final newline."""
    if accum.held_for_check and not accum.was_cancelled and not reply_round.calls:
        if tail := scaffold.flush():
            accum.shown.append(tail)


async def _run_tool_calls(
    settings: Settings,
    redis: Redis,
    ctx: StreamContext,
    reply_round: _ReplyRound,
    accum: StreamAccum,
    round_from: tuple[int, int],
    *,
    on_status: StreamStatusFn | None,
    should_cancel: Callable[[], bool] | None,
) -> _ReplyRound | None:
    """Run the call's tool calls and return the next call, which answers from their results;
    None when a Stop came while they ran. What the call wrote before its search had no results to go on
    ("this is a current-events question, so I'll check the latest reporting"): it held the
    place while the search ran, and the answer after it is the reply. Done carries the
    answer, so the phone draws it in its place."""
    written, shown_from = round_from
    text_before = "".join(accum.parts[written:])
    await reply_calls.answer_into_turn(
        settings,
        redis,
        ctx,
        reply_round.calls,
        text_before,
        offered=reply_calls.tool_names(reply_round.tools),
        on_status=on_status,
        should_cancel=should_cancel,
    )
    if should_cancel and should_cancel():
        accum.mark_user_stop()
        return None
    lead = reply_round.lead
    if text_before:
        accum.retract(written, shown_from)
        # Said aloud (live talk), its last words ran into the answer's first.
        lead = "\n\n"
        if on_status is not None:
            await on_status("composing")
    # A reply asked again already is asked again no more (review, #2882).
    return _ReplyRound(tools=[], lead=lead, again=reply_round.again)


@dataclass(frozen=True)
class _RoundHooks:
    """What every model call of one reply reports to, and asks before it tries a model."""

    health: ReplyHealth
    may_try: Callable[[str], Awaitable[bool]] | None
    on_reasoning: StreamReasoningFn | None
    on_status: StreamStatusFn | None
    # Whether a STEM reply may still ask a model's cheapest hosts, and their rest once they
    # fail (``stem_hosts_gate``).
    stem_hosts: StemHostsGate
    # A STEM reply (``stem_reply``), read once for all its calls.
    stem: bool


def _answer_stream(
    deps: ChatTurnDeps,
    settings: Settings,
    ctx: StreamContext,
    reply_round: _ReplyRound,
    hooks: _RoundHooks,
    usage: dict[str, int],
) -> AsyncIterator[str]:
    """Keep the output instructions local to this request, out of saved history."""
    # A spoken turn's voice note rides in the user's line of each call (``VOICE_TURN_NOTE``).
    messages = ctx.prompt_messages
    if settings.spoken_turn:
        messages = with_note_in_user_line(messages, VOICE_TURN_NOTE)
    elif ctx.wants_follow_ups:
        messages = with_question_prefix(messages)
    return deps.llm.stream_chat_completion(
        settings=settings,
        model_alias=ctx.model,
        messages=messages,
        max_tokens=ctx.max_output_tokens,
        usage=usage,
        fallback_aliases=ctx.fallback_models,
        stream_meta=reply_round.meta,
        on_reasoning=hooks.on_reasoning,
        thinking=ctx.thinking,
        attempts=hooks.health.attempts,
        on_thinking=thinking_status(hooks.on_status, hooks.health.started),
        may_try=hooks.may_try,
        tools=reply_round.tools or None,
        tool_calls=reply_round.calls,
        require_tool=reply_round.require,
        stem=hooks.stem,
        stem_hosts_open=hooks.stem_hosts,
        stem_hosts_rest=hooks.stem_hosts.rest,
    )


async def _stream_round(
    deps: ChatTurnDeps,
    settings: Settings,
    ctx: StreamContext,
    reply_round: _ReplyRound,
    hooks: _RoundHooks,
    *,
    usage: dict[str, int],
    should_cancel: Callable[[], bool] | None,
    accum: StreamAccum,
    scaffold: ReplyFilter,
) -> AsyncGenerator[str]:
    """One model call's tokens, added to the reply; its tool calls land on the round."""
    ctx.related_questions = None
    questions = QuestionStream()
    llm_stream = _answer_stream(deps, settings, ctx, reply_round, hooks, usage)
    controlled = until_control_run(llm_stream, ctx.user_message_content or "")
    enabled = ctx.wants_follow_ups and not settings.spoken_turn
    guarded = questions.answer(controlled) if enabled else controlled
    started, shown_from, recital = len(accum.parts), len(accum.shown), PromptRecital()
    try:
        async for token in guarded:
            if should_cancel and should_cancel():
                accum.mark_user_stop()
                break
            if not token:
                continue
            if not accum.parts:
                # The user's row commits beside the provider's time to first
                # token. No token goes out before it has: a reply to a message
                # that never saved would be neither stored nor charged. The
                # model did answer, so a failed save is not its health sample.
                hooks.health.first_token()
                await await_user_message_persist(ctx)
                if ctx.timing is not None:
                    ctx.timing.mark_first_token()
            if reply_round.lead:
                token, reply_round.lead = reply_round.lead + token, ""
            accum.parts.append(token)
            if recital.feed(token):
                if not reply_round.again:
                    # A model's slip on a plain request: written again once, by the next model.
                    accum.retract(started, shown_from, restorable=False)
                    accum.rewritten, reply_round.filtered = True, (ctx.model,)
                    break
                yield await _in_place_of_the_prompt(ctx, accum, started, shown_from, hooks)
                break
            if ctx.answer_photo is not None and ctx.answer_photo.watching:
                ctx.answer_photo.feed("".join(accum.parts))
            visible = scaffold.feed(token)
            if not visible:
                continue
            accum.shown.append(visible)
            yield visible
            # Stop can land while we are parked on this yield. The consumer
            # resumes us so we halt before the next provider read and save.
            if should_cancel and should_cancel():
                accum.mark_user_stop()
                break
        if not accum.was_cancelled and not reply_round.calls:
            ctx.related_questions = questions.result
    except ModelUnavailableError as exc:
        # Cut partway by a provider's filter: asked again (``_after_a_filter``), once.
        cut = exc.cause == CONTENT_FILTER and len(accum.parts) > started
        if not cut or reply_round.again or accum.was_cancelled:
            raise
        cut_alias = exc.failed_alias or ctx.model
        failed = [a.alias for a in hooks.health.attempts if a.failed and a.alias != cut_alias]
        reply_round.filtered = (cut_alias, *failed)
    except asyncio.CancelledError:
        clear_task_cancellation()
        accum.mark_user_stop()
        raise
    finally:
        await guarded.aclose()
        await controlled.aclose()
        close = getattr(llm_stream, "aclose", None)
        if close is not None:
            if accum.was_cancelled:
                # Closed here, bounded: the gateway settles the stopped attempt's bill
                # into ``usage`` as it closes, which the charge then reads, once. Closed
                # in the background, that bill landed after the charge and a stop paid
                # twice (review of #2596). The provider socket closes on its own.
                await _close_stopped_stream(close)
            else:
                await close()
