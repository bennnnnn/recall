import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import suppress
from typing import Any, NamedTuple

from app.core.background_tasks import create_background_task
from app.core.config import Settings
from app.gateways import llm_spend, mock_llm, provider_call
from app.gateways.content_filter import log_filtered
from app.gateways.control_chars import ControlChars
from app.gateways.prompt_cache import with_cache_breakpoint
from app.gateways.provider_call import ModelUnavailableError as ModelUnavailableError
from app.gateways.stream_signals import (
    ANY_HOST_CAUSES,
    CONTENT_FILTER,
    FILTER_ENDED,
    REQUEST_FAULT,
    THOUGHT_OUT,
    FirstReplyWatch,
    PromptShape,
    StreamAttempt,
    first_reply_cap,
    prompt_shape,
    provider_fault,
    reasoning_delta,
)
from app.gateways.stream_thinking import (
    AttemptThinking,
    StreamClock,
    ThinkingPlan,
    as_attempt,
)
from app.gateways.stream_tool_calls import StreamedToolCalls, ToolOffer
from app.gateways.stream_usage import apply_usage

# The completion kinds split out of this module are its public surface too.
from app.gateways.structured_completion import complete_structured as complete_structured
from app.gateways.text_completion import complete_text as complete_text
from app.gateways.text_tool_calls import TextToolCalls
from app.gateways.think_stripper import ThinkStripper
from app.gateways.tool_completion import complete_with_tools as complete_with_tools
from app.gateways.vision_completion import vision_completion as vision_completion
from app.models.model_catalog import ChatModel

logger = logging.getLogger(__name__)


async def stream_chat_completion(
    *,
    settings: Settings,
    model_alias: str,
    messages: list[dict[str, Any]],
    max_tokens: int,
    usage: dict[str, int] | None = None,
    fallback_aliases: list[str] | None = None,
    stream_meta: dict[str, str] | None = None,
    on_reasoning: Callable[[str], Awaitable[None]] | None = None,
    thinking: bool | str | None = None,
    attempts: list[StreamAttempt] | None = None,
    on_thinking: Callable[[], Awaitable[None]] | None = None,
    may_try: Callable[[str], Awaitable[bool]] | None = None,
    tools: list[dict[str, Any]] | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    require_tool: str | None = None,
    stem: bool = False,
    stem_hosts_open: Callable[[str], Awaitable[bool]] | None = None,
    stem_hosts_rest: Callable[[str], Awaitable[None]] | None = None,
) -> AsyncIterator[str]:
    """Stream one reply, moving down ``fallback_aliases`` until a model answers. ``attempts``
    records each model tried: whether it failed (before its text, or partway), how fast it
    started. ``on_thinking`` runs when one reasons first; ``may_try`` is asked before each but
    the last (False passes it by). ``tools`` go to a model that takes them, its calls land on
    ``tool_calls`` (a call answers too); it must call ``require_tool`` if named. ``stem``: a
    STEM reply, whose cheapest hosts ``stem_hosts_open`` closes and ``stem_hosts_rest`` rests."""
    if mock_llm.should_mock_llm(settings):
        logger.info("Using mock LLM stream for alias=%s", model_alias)
        if stream_meta is not None:
            stream_meta["model_alias"] = model_alias
        async for token in mock_llm.mock_stream(messages=messages):
            yield token
        return

    aliases = [model_alias, *(fallback_aliases or [])]
    shape = prompt_shape(messages)
    last_error: ModelUnavailableError | None = None
    plan = ThinkingPlan(settings, thinking)
    hosts = _StemHosts(stem, stem_hosts_open, stem_hosts_rest)

    for index, alias in enumerate(aliases):
        has_next = index < len(aliases) - 1
        if await _passed_over(alias, has_next, may_try, hosts):
            continue
        lead = _BlankLead()
        # Only a kept attempt merges into `usage`; a discarded one counts as global spend.
        attempt_usage: dict[str, int] = {}
        attempt_calls: list[dict[str, Any]] = []
        route, attempt, think, cap, open_wait = _attempt_plan(
            settings, alias, plan, hosts, has_next=has_next, shape=shape
        )
        if attempts is not None:
            attempts.append(attempt)
        try:
            if stream_meta is not None:
                stream_meta.pop("finish_reason", None)
            async for token in _stream_chat_once(
                settings=settings,
                model_alias=alias,
                messages=messages,
                max_tokens=max_tokens,
                usage=attempt_usage,
                on_reasoning=on_reasoning,
                stream_meta=stream_meta,
                thinking=think,
                first_content_timeout_seconds=cap,
                open_timeout_seconds=open_wait,
                attempt=attempt,
                on_thinking=on_thinking,
                tools=ToolOffer(tools, require_tool) if tools else None,
                tool_calls=attempt_calls,
                stem=attempt.stem_hosts,
            ):
                if released := lead.release(token):
                    await hosts.answered(alias)  # before the first word leaves
                for piece in released:
                    yield piece
            if lead.started or attempt_calls:
                await _keep(attempt, tool_calls, attempt_calls, stream_meta, hosts)
                return
            raise _answered_nothing(alias, aliases[index + 1] if has_next else None, attempt, think)
        except ModelUnavailableError as exc:
            last_error = exc
            await _attempt_failed(exc, attempt, hosts, started=lead.started, has_next=has_next)
            # Text already shown: a fallback would join two replies into one saved reply.
            if lead.started:
                raise
            if _hands_on(exc, aliases, index, route, plan, hosts, attempt, settings, stream_meta):
                continue
            failed = exc.failed_alias or alias
            if stream_meta is not None:
                stream_meta["model_alias"] = failed
            raise ModelUnavailableError.for_alias(failed, cause=exc.cause) from exc
        finally:  # billed, kept or not: global spend, and the reply's usage when it kept it
            kept = usage if lead.started or attempt_calls else None
            llm_spend.settle_stream_attempt(alias, attempt_usage, shape.chars, attempt, kept)

    if last_error is not None:
        raise last_error


async def _passed_over(
    alias: str,
    has_next: bool,
    may_try: Callable[[str], Awaitable[bool]] | None,
    hosts: "_StemHosts",
) -> bool:
    """Whether ``alias`` is passed over (another turn holds its probe); else its STEM hosts
    are settled for this attempt, after any probe it claimed (``_StemHosts.ask``)."""
    if has_next and may_try is not None and not await may_try(alias):
        logger.info("Chat stream %s passed over: another turn is probing it", alias)
        return True
    await hosts.ask(alias)
    return False


class _AttemptPlan(NamedTuple):
    route: ChatModel
    attempt: StreamAttempt
    think: AttemptThinking
    cap: float | None
    open_wait: float


def _attempt_plan(
    settings: Settings,
    alias: str,
    plan: ThinkingPlan,
    hosts: "_StemHosts",
    *,
    has_next: bool,
    shape: PromptShape,
) -> _AttemptPlan:
    """One attempt's route, record, thinking, first-reply cap and open wait. An attempt on the
    STEM hosts gives way like one with a model after it: failing there, it hands on to the
    same model's usual hosts (``_StemHosts.gave_up``)."""
    route = provider_call.resolve_route(alias)
    attempt = StreamAttempt(alias, stem_hosts=hosts.wanted(alias, route))
    gives_way = has_next or attempt.stem_hosts
    think = plan.attempt(route, has_next=gives_way)
    cap = first_reply_cap(settings, alias, think.level, has_next=gives_way, prompt=shape)
    return _AttemptPlan(route, attempt, think, cap, _open_wait(settings, has_next=gives_way))


class _StemHosts:
    """A STEM reply's cheapest full-precision hosts (``provider_call.STEM_HOSTS``), given up
    for a model whose attempt failed there before its text (none left matching the filter
    answers 404 "No endpoints found"; or a 429, a stall past the first-reply cap, a timeout, a
    5xx): that model is asked once more, at once, on its usual hosts. A content filter or a
    question thought on without end would fail on any host, and hands on as it always does."""

    def __init__(
        self,
        stem: bool,
        open_for: Callable[[str], Awaitable[bool]] | None = None,
        rest: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        self.stem = stem
        self.open_for = open_for
        self.rest = rest
        # Models whose cheapest hosts refused this reply's request (a 4xx): the pool is at
        # fault only if the model's usual hosts then answer it (``answered``); a request any
        # host refuses (too large, a schema) rests nothing.
        self.unconfirmed: set[str] = set()
        self.given_up: set[str] = set()
        # Models whose cheapest hosts the caller closed to this call (``ask``).
        self.closed: set[str] = set()
        # The places in the reply's model list whose attempt failed on the STEM hosts: no try
        # of the model's usual hosts, so no use of a one-model user's one retry (``_try_again``).
        self.failed_at: set[int] = set()

    async def ask(self, alias: str) -> None:
        """Before ``alias`` is tried: on a STEM reply, a model priced on the STEM hosts asks
        the caller whether they are open to it (they rest after failing, and a recovering
        model's probe is answered on its usual hosts: ``stream_health.stem_hosts_gate``). No
        other model is asked about."""
        if not self.stem or self.open_for is None or alias in self.given_up | self.closed:
            return
        if not provider_call.resolve_route(alias).stem_hosts_by_price:
            return
        if not await self.open_for(alias):
            self.closed.add(alias)

    async def failed(self, alias: str, cause: str | None) -> None:
        """``alias`` failed on the cheapest hosts, before its text or after: they rest at once
        (``rest``), so turns starting meanwhile skip them, but for a failure any host would
        repeat (``ANY_HOST_CAUSES``) and a refused request, which waits for the usual hosts'
        answer."""
        if cause in ANY_HOST_CAUSES:
            return
        if cause == REQUEST_FAULT:
            self.unconfirmed.add(alias)
        elif self.rest is not None:
            await self.rest(alias)

    async def answered(self, alias: str) -> None:
        """``alias`` answered on its usual hosts (its first text, or a tool call): a request
        its cheapest hosts refused was no fault of the request's, so they rest, then and not
        when the reply ends."""
        if alias in self.unconfirmed:
            self.unconfirmed.discard(alias)
            if self.rest is not None:
                await self.rest(alias)

    def wanted(self, alias: str, route: ChatModel) -> bool:
        """This attempt goes to the STEM hosts: a STEM reply, on a model priced there
        (``stem_hosts_by_price``), neither given up nor closed to this call. Any other runs on
        its usual hosts."""
        return (
            self.stem
            and route.stem_hosts_by_price
            and alias not in self.given_up
            and alias not in self.closed
        )

    def gave_up(
        self, exc: ModelUnavailableError, aliases: list[str], index: int, route: ChatModel
    ) -> bool:
        alias = aliases[index]
        if exc.cause in ANY_HOST_CAUSES or not self.wanted(alias, route):
            return False
        self.given_up.add(alias)
        self.failed_at.add(index)
        aliases.insert(index + 1, alias)
        logger.warning(
            "Chat stream %s: STEM hosts failed (%s); trying its usual hosts", alias, exc.cause
        )
        return True

    def tried_before(self, aliases: list[str], alias: str) -> bool:
        """Whether the last slot's model was already tried in the slot before it, passing over
        each slot that failed on the STEM hosts: that try asked no usual hosts, so it is no
        try of the model's own (a thinking drop or a retry before it still is)."""
        earlier = [i for i in range(len(aliases) - 1) if i not in self.failed_at]
        return bool(earlier) and aliases[earlier[-1]] == alias


def _note_filtered(alias: str, *, started: bool, has_next: bool) -> None:
    """A content filter withheld this attempt: before its text the next model answers;
    after it the caller decides (chat takes the text back and asks again, once:
    ``stream_paths._after_a_filter``)."""
    outcome = "partway" if started else "next model" if has_next else "no model left"
    log_filtered(alias, "stream", outcome)


class _BlankLead:
    """A reply's opening tokens held until the first that is not whitespace: a whitespace-only
    "success" stream (a flaky provider's quirk) falls through instead of locking in an empty
    reply."""

    def __init__(self) -> None:
        self.pending: list[str] = []
        self.started = False

    def release(self, token: str) -> list[str]:
        """The tokens to stream now: none while the reply is only whitespace, then every held
        one at once, then each as it comes."""
        if self.started:
            return [token]
        self.pending.append(token)
        if not "".join(self.pending).strip():
            return []
        self.started = True
        released, self.pending = self.pending, []
        return released


def _hands_on(
    exc: ModelUnavailableError,
    aliases: list[str],
    index: int,
    route: ChatModel,
    plan: ThinkingPlan,
    hosts: "_StemHosts",
    attempt: StreamAttempt,
    settings: Settings,
    stream_meta: dict[str, str] | None,
) -> bool:
    """Whether a model that failed before its text hands the reply on: to itself on its usual
    hosts (``_StemHosts``) or without its thinking, to the next model, or to itself once more
    (``_try_again``)."""
    if hosts.gave_up(exc, aliases, index, route):
        return True
    has_next = index < len(aliases) - 1
    if exc.cause == THOUGHT_OUT and plan.drop(aliases, route, last=not has_next):
        return True
    if has_next:
        logger.warning("Chat stream %s unavailable; trying %s", attempt.alias, aliases[index + 1])
        return True
    return _try_again(aliases, exc, attempt, settings, stream_meta, hosts)


async def _attempt_failed(
    exc: ModelUnavailableError,
    attempt: StreamAttempt,
    hosts: "_StemHosts",
    *,
    started: bool,
    has_next: bool,
) -> None:
    """Record a failed attempt: its cause, its STEM hosts' fault (``_StemHosts.failed``) and a
    content filter's note."""
    attempt.end(failed=True, cause=exc.cause)
    if attempt.stem_hosts:
        await hosts.failed(attempt.alias, exc.cause)
    if exc.cause in (CONTENT_FILTER, FILTER_ENDED):
        _note_filtered(attempt.alias, started=started, has_next=has_next)


async def _keep(
    attempt: StreamAttempt,
    tool_calls: list[dict[str, Any]] | None,
    attempt_calls: list[dict[str, Any]],
    stream_meta: dict[str, str] | None,
    hosts: "_StemHosts",
) -> None:
    """The attempt answered: its calls are the reply's, and its model named. Its usage
    joins the reply's as the attempt settles (``llm_spend.settle_stream_attempt``). Its
    model's cheapest hosts, which refused this request, rest (``_StemHosts.answered``)."""
    await hosts.answered(attempt.alias)
    attempt.end(failed=False)
    if tool_calls is not None:
        tool_calls.extend(attempt_calls)
    if stream_meta is not None:
        stream_meta["model_alias"] = attempt.alias


# A reply the provider ended itself, at the length limit or a filter: the same request
# ends the same way.
_FINAL_FINISH_REASONS = frozenset({"length", "max_tokens", "content_filter"})
_LENGTH_FINISH_REASONS = frozenset({"length", "max_tokens"})
_FILTER_FINISH_REASON = "content_filter"
# A retry gives a reply that never got going a second chance, not a second full reply.
# Thinking that ran out was already tried again without (``ThinkingPlan.drop``).
# A content filter reads the same request the same way.
_NO_RETRY_CAUSES = frozenset(
    {REQUEST_FAULT, "rate_limit", THOUGHT_OUT, CONTENT_FILTER, FILTER_ENDED}
)


def _try_again(
    aliases: list[str],
    exc: ModelUnavailableError,
    attempt: StreamAttempt,
    settings: Settings,
    stream_meta: dict[str, str] | None,
    hosts: "_StemHosts",
) -> bool:
    """The last model failed before any text: it is tried once more (appended to ``aliases``),
    as a one-model user has no backup. Not when the provider refused or rate-limited the
    request, ended the reply itself, a wait timed out past the connect timeout (a hung provider
    kept a one-model user 60 to 120 s, 2026-11-01), or it ran longer than a stalled start; nor
    twice (a try before it; one that failed on the STEM hosts is none: ``_StemHosts``)."""
    alias = attempt.alias
    if exc.cause in _NO_RETRY_CAUSES or hosts.tried_before(aliases, alias):
        return False
    if stream_meta is not None and stream_meta.get("finish_reason") in _FINAL_FINISH_REASONS:
        return False
    elapsed = (attempt.elapsed_ms or 0) / 1000
    stalled_start = _open_wait(settings, has_next=False) + settings.chat_stream_timeout_seconds
    timed_out = exc.cause == "timeout" and elapsed > settings.chat_stream_connect_timeout_seconds
    if timed_out or elapsed > stalled_start:
        return False
    logger.warning("Chat stream %s answered nothing; trying it once more", alias)
    aliases.append(alias)
    return True


def _open_wait(settings: Settings, *, has_next: bool) -> float:
    """How long one attempt waits for its stream to open: short, so the next model can take
    over; the last model has none (a slow opening is a slow reply), so it gets the idle one."""
    if has_next:
        return settings.chat_stream_connect_timeout_seconds
    return max(settings.chat_stream_connect_timeout_seconds, settings.chat_stream_timeout_seconds)


def _answered_nothing(
    alias: str, fallback: str | None, attempt: StreamAttempt, think: AttemptThinking
) -> ModelUnavailableError:
    """No text came. When the attempt thought and the provider ended it at the length limit,
    its thinking used the reply's tokens: the next attempt goes without (``THOUGHT_OUT``).
    When the provider ended it at its content filter, the filter withheld it, as a filter's
    error does, but after running the prompt (``FILTER_ENDED``): any host would, so no STEM
    pool rests over it, and it is billed, unlike a filter's refusal."""
    filtered = attempt.finish_reason == _FILTER_FINISH_REASON
    thought_out = think.budget > 0 and attempt.finish_reason in _LENGTH_FINISH_REASONS
    logger.warning(
        "Chat stream %s returned no content%s%s",
        alias,
        " (content filter)" if filtered else " (thinking used its tokens)" if thought_out else "",
        f"; retrying with fallback {fallback}" if fallback else "",
    )
    cause = FILTER_ENDED if filtered else THOUGHT_OUT if thought_out else "empty"
    return ModelUnavailableError.for_alias(alias, cause=cause)


def _call_kwargs(
    settings: Settings,
    route: ChatModel,
    thinking: AttemptThinking | bool | str | None,
    offer: ToolOffer | None,
    *,
    stem: bool = False,
) -> tuple[dict[str, Any], StreamedToolCalls | None]:
    """The streamed call's provider arguments, and where its tool calls fold: None when
    the model was offered none (one that takes no tools gets none)."""
    thinking = as_attempt(thinking)
    kwargs = provider_call.litellm_kwargs(
        settings, route, latency_sensitive=True, thinking=thinking.level, stem=stem
    )
    calls = StreamedToolCalls() if offer and offer.tools and route.supports_tools else None
    if offer is not None and calls is not None:
        kwargs.update(tools=offer.tools, tool_choice=offer.choice())
    return kwargs, calls


_PROVIDER_CLOSE_TIMEOUT_SECONDS = 2.0


async def _close_provider_stream(close: Callable[[], Awaitable[None]]) -> None:
    """Close the provider socket after a stop without blocking the caller."""
    with suppress(Exception, asyncio.CancelledError):
        await asyncio.wait_for(close(), _PROVIDER_CLOSE_TIMEOUT_SECONDS)


class _ChunkRead(NamedTuple):
    # Reply text the chunk releases (the think filter may hold some back).
    text: str
    # The model is seen thinking: reasoning on its own channel, or text held as one.
    thinking: bool
    # The provider sent reasoning or text at all.
    delta: bool
    # The chunk carried a tool call.
    called: bool = False
    # The provider's finish_reason on this chunk, if any.
    finish: str | None = None
    # How much reasoning text the chunk carried.
    reasoned: int = 0


def _read_chunk(
    chunk: Any,
    *,
    usage: dict[str, int] | None,
    stream_meta: dict[str, str] | None,
    stripper: ThinkStripper,
    calls: StreamedToolCalls | None = None,
    text_calls: TextToolCalls | None = None,
    controls: ControlChars | None = None,
) -> _ChunkRead:
    """What one provider chunk shows. ``calls`` is None when the request offered no
    tools: a stray call is not read. ``text_calls`` holds a call written as text."""
    apply_usage(usage, chunk)
    choices = getattr(chunk, "choices", None) or []
    if not choices:
        return _ChunkRead("", thinking=False, delta=False)
    reason = getattr(choices[0], "finish_reason", None)
    finish = str(reason) if reason else None
    if finish and stream_meta is not None:
        stream_meta["finish_reason"] = finish
    delta = getattr(choices[0], "delta", None)
    reasoning = reasoning_delta(delta)
    content = getattr(delta, "content", None) or "" if delta is not None else ""
    shown = controls.feed(content) if content and controls is not None else content
    text = stripper.feed(shown) if shown else ""
    if text and text_calls is not None:
        found_before = text_calls.found
        text = text_calls.feed(text)
        called_in_text = text_calls.found and not found_before
    else:
        called_in_text = False
    called = calls is not None and calls.fold(getattr(delta, "tool_calls", None))
    called = called or (called_in_text and calls is not None)
    delta_seen = reasoning or bool(content) or called
    reasoned = len(getattr(delta, "reasoning_content", "")) if reasoning else 0
    thinking = reasoning or stripper.holding_thought
    return _ChunkRead(text, thinking, delta_seen, called, finish, reasoned)


async def _tell_thinking(on_thinking: Callable[[], Awaitable[None]], model_alias: str) -> None:
    """Best-effort: a status that fails to reach the client is not the model's failure."""
    try:
        await on_thinking()
    except Exception:
        logger.warning("Thinking status failed for alias=%s", model_alias, exc_info=True)


async def _stream_chat_once(
    *,
    settings: Settings,
    model_alias: str,
    messages: list[dict[str, Any]],
    max_tokens: int,
    usage: dict[str, int] | None = None,
    on_reasoning: Callable[[str], Awaitable[None]] | None = None,
    stream_meta: dict[str, str] | None = None,
    first_content_timeout_seconds: float | None = None,
    open_timeout_seconds: float | None = None,
    thinking: AttemptThinking | bool | str | None = None,
    attempt: StreamAttempt | None = None,
    on_thinking: Callable[[], Awaitable[None]] | None = None,
    tools: ToolOffer | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    stem: bool = False,
) -> AsyncIterator[str]:
    """One model's stream. ``first_content_timeout_seconds`` caps the wait for its first
    text or reasoning (``stream_signals.first_reply_cap``); a tool call ends it too.
    ``open_timeout_seconds`` (default the connect timeout) bounds the open. A ``thinking``
    attempt's budget adds to ``max_tokens``, its ceiling bounds the wait for its text."""
    open_seconds = open_timeout_seconds or settings.chat_stream_connect_timeout_seconds
    route = provider_call.resolve_route(model_alias)
    think = as_attempt(thinking)
    answer_by = think.answer_by()
    kwargs, calls = _call_kwargs(settings, route, think, tools, stem=stem)
    stripper, controls = ThinkStripper(), ControlChars()  # ``control_chars``: no stray escapes
    text_calls = TextToolCalls(calls)
    # Signature kept so WS/SSE callers stay unchanged; CoT is not forwarded.
    _ = on_reasoning
    watch = FirstReplyWatch(first_content_timeout_seconds)
    response = None
    try:
        # A first-reply cap also bounds the wait for the stream to open.
        async with asyncio.timeout(watch.bound(open_seconds)):
            response = await provider_call.acompletion(
                model=route.model,
                messages=with_cache_breakpoint(
                    messages,
                    route,
                    enabled=settings.prompt_cache_breakpoints_enabled,
                    history=settings.prompt_cache_history_breakpoint_enabled,
                ),
                stream=True,
                max_tokens=max_tokens + think.budget,
                stream_options={"include_usage": True},
                **kwargs,
            )
        clock = StreamClock(settings, watch, answer_by, think)
        stream_iter = response.__aiter__()

        async def _next_chunk() -> Any | None:
            try:
                return await stream_iter.__anext__()
            except StopAsyncIteration:
                return None

        while True:
            if (stop := clock.stop_reason()) is not None:
                raise _cut_off(model_alias, stop, clock, usage)
            try:
                chunk = await asyncio.wait_for(_next_chunk(), timeout=clock.next_wait())
            except TimeoutError as exc:
                stop = clock.stop_reason() or clock.idle_reason()
                raise _cut_off(model_alias, stop, clock, usage) from exc
            if chunk is None:
                break
            read = _read_chunk(
                chunk,
                usage=usage,
                stream_meta=stream_meta,
                stripper=stripper,
                calls=calls,
                text_calls=text_calls,
                controls=controls,
            )
            if attempt is not None:
                attempt.saw(delta=read.delta, finish=read.finish, text=read.text)
            clock.reasoned(read.reasoned)
            watch.shown_text = watch.shown_text or read.called  # a call begins the reply
            if watch.saw(text=read.text, thinking=read.thinking) and on_thinking is not None:
                await _tell_thinking(on_thinking, model_alias)
            if read.text:
                yield read.text
        held = stripper.feed(controls.flush()) + stripper.flush()
        tail = text_calls.feed(held) + text_calls.flush()
        if tail:
            yield tail
        if tool_calls is not None and calls is not None:
            tool_calls.extend(calls.calls())
    except TimeoutError as exc:
        # Only the wait for the stream to open raises one here.
        raise _did_not_open(model_alias, watch.expired(), open_seconds) from exc
    except ModelUnavailableError:
        raise
    except Exception as exc:
        raise _provider_failed(model_alias, exc) from exc
    finally:
        await _close_response(response)


def _provider_failed(model_alias: str, exc: Exception) -> ModelUnavailableError:
    """The error a provider's failure raises, logged with its traceback; a content filter is
    logged once, at warning, by the caller (``_note_filtered``). Called inside the except."""
    cause = provider_fault(exc)
    if cause != CONTENT_FILTER:
        logger.exception("LiteLLM streaming failed for alias=%s", model_alias)
    return ModelUnavailableError.for_alias(model_alias, cause=cause)


async def _close_response(response: Any) -> None:
    """Close a provider stream. A stop cancels the reply's task: awaiting the socket close
    then either raises again at once or waits out the provider, and the partial reply
    never gets saved, so it closes in the background."""
    close = getattr(response, "aclose", None)
    if close is None:
        return
    task = asyncio.current_task()
    if task is not None and task.cancelling():
        create_background_task(_close_provider_stream(close), name="close_provider_stream")
    else:
        with suppress(Exception):
            await close()


def _did_not_open(model_alias: str, cap: str | None, open_seconds: float) -> ModelUnavailableError:
    """The stream never opened: within the first-reply ``cap``, when one ran out."""
    reason = cap or f"connect {open_seconds}s"
    logger.warning("LiteLLM stream for alias=%s did not open: %s", model_alias, reason)
    cause = "cap" if cap is not None else "timeout"
    return ModelUnavailableError.for_alias(model_alias, cause=cause)


def _cut_off(
    model_alias: str, stop: tuple[str, str], clock: StreamClock, usage: dict[str, int] | None
) -> ModelUnavailableError:
    """We ended the stream: what it reasoned counts toward spend, as the provider billed it."""
    clock.meter_cut(usage)
    return _gave_up(model_alias, *stop)


def _gave_up(model_alias: str, ran_out: str, cause: str) -> ModelUnavailableError:
    logger.warning("LiteLLM stream for alias=%s gave up: %s", model_alias, ran_out)
    return ModelUnavailableError.for_alias(model_alias, cause=cause)
