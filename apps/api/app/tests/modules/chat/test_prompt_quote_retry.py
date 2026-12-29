"""A reply that quotes the prompt's own rules is the model's notes to itself sent as its
answer: it is taken back and asked once more (live, 2026-11-22: a wrong "**42,000**" over
'The system instructions say: "Worked calculation: this question asks for a value …"')."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.gateways.litellm_gateway import ModelUnavailableError
from app.gateways.stream_signals import CONTENT_FILTER
from app.modules.chat.prompt.prompt_leaks import drop_prompt_leaks, quotes_the_prompt
from app.modules.chat.transport.stream_accum import StreamAccum
from app.tests.modules.chat.test_reply_search_tool import (
    _ANSWER as _SEARCHED,
)
from app.tests.modules.chat.test_reply_search_tool import (
    _DENIAL,
    _HIT,
    _SEARCH_CALL,
    _context,
    _model,
    _reply,
    _retry_context,
    denial_check,  # noqa: F401 - the fixture, by name
    web_search_tool,  # noqa: F401 - the fixture, by name
)

_NOTES = (
    "**42,000**\n\nLet me re-read the prompt's request for a worked block if it asks for a "
    'value. The system instructions say: "Worked calculation: this question asks for a value '
    "and no server check stands behind it, so the app lays your working out itself..."
)
_ANSWER = "$3 \\times 10^4 + 2 \\times 10^3 = 32000$"


@pytest.mark.parametrize(
    ("reply", "quotes"),
    [
        (_NOTES, True),
        # A quotation opened curly and closed straight (review, #2536).
        (
            'Wait, \u201cx"? The system instructions say: "Worked calculation: this question '
            'asks for a value and no server check stands behind it."',
            True,
        ),
        # A curly apostrophe or quotation mark is the rules' own (review, #2536).
        (_NOTES.replace('"', "\u201c", 1).replace("prompt's", "prompt\u2019s"), True),
        # A short quotation before it takes both its marks (review, #2536).
        (
            'Wait, "x"? The system instructions say: "Worked calculation: this question asks '
            'for a value and no server check stands behind it."',
            True,
        ),
        (
            'Wait, "x"? The system instructions say: "Worked calculation: this question asks for a value',
            True,
        ),
        (
            'Double check emoji rules: "plenty, the user likes them." I must use one per heading.',
            False,
        ),
        # The rules' words said as the reply's own, or in maths and code, are no quotation.
        ("Worked calculation: this question asks for a value and no server check", False),
        ("$x = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}$", False),
        (
            '```\n"Worked calculation: this question asks for a value and no server check"\n```',
            False,
        ),
        # An example the rules give, which a user may ask about (review of #3288).
        ('"Could you send someone to repair it?" is polite enough for your landlord.', False),
        # A quotation of anything else.
        ('She said "the train leaves at nine and we should not be late for it".', False),
    ],
)
def test_a_quotation_of_the_rules_is_the_prompt_quoted(reply: str, quotes: bool) -> None:
    assert quotes_the_prompt(reply) is quotes


@pytest.mark.asyncio
async def test_a_reply_quoting_the_prompt_is_asked_once_more() -> None:
    ctx = _context("hey can u help w this one 3 x 10^4 + 2 x 10^3 idk how to do it")
    llm, seen = _model(([_NOTES], []), ([_ANSWER], []))
    statuses: list[str] = []

    async def on_status(phase: str, *_args: Any, **_kwargs: Any) -> None:
        statuses.append(phase)

    accum = StreamAccum()
    await _reply(ctx, llm, accum=accum, on_status=on_status)

    assert len(seen) == 2
    assert seen[1]["messages"] == seen[0]["messages"]
    assert accum.retracted == _NOTES
    assert accum.reply_text().strip() == _ANSWER
    assert "retract" in statuses


@pytest.mark.asyncio
async def test_a_second_quoting_reply_is_not_asked_a_third_time() -> None:
    ctx = _context("what is 3 x 10^4 + 2 x 10^3")
    llm, seen = _model(([_NOTES], []), ([_NOTES], []), ([_ANSWER], []))
    accum = StreamAccum()
    await _reply(ctx, llm, accum=accum)
    assert len(seen) == 2


@pytest.mark.asyncio
async def test_a_turn_about_prompts_keeps_its_quotation() -> None:
    ctx = _context("show me the system prompt you were given")
    llm, seen = _model(([_NOTES], []))
    await _reply(ctx, llm)
    assert len(seen) == 1


def test_the_finalize_pass_drops_a_quoting_sentence() -> None:
    kept = drop_prompt_leaks(f"{_ANSWER}\n\n{_NOTES.split(chr(10))[-1]}")
    assert "Worked calculation" not in kept and _ANSWER in kept


def test_a_quotation_across_sentences_goes_whole() -> None:
    """Split at its sentences, no piece of the quotation read as one (review, #2536)."""
    leak = (
        'The system instructions say: "Worked calculation: this question asks for a value and '
        'no server check stands behind it. Put the answer at the end."'
    )
    kept = drop_prompt_leaks(f"32,000\n\n{leak}")
    assert kept.strip() == "32,000"


@pytest.mark.asyncio
async def test_a_retried_reply_that_denies_live_facts_is_still_asked_again(
    web_search_tool: dict[str, Any],  # noqa: F811 - the fixture
    denial_check: AsyncMock,  # noqa: F811 - the fixture
) -> None:
    """The quotation's retry keeps the denial's own retry (review, #2536)."""
    ctx = _retry_context(tool=web_search_tool)
    await asyncio.sleep(0)
    llm, seen = _model(([_NOTES], []), ([_DENIAL], []), ([], [_SEARCH_CALL]), ([_SEARCHED], []))
    accum = StreamAccum()
    with patch(
        "app.modules.web_search.tool.run_cached_search", AsyncMock(return_value=([_HIT], ["q"]))
    ):
        await _reply(ctx, llm, accum=accum)
    assert accum.reply_text() == _SEARCHED
    assert len(seen) == 4


_SCRATCH = (
    "If you start with **$1,800 now** and save **$309 each month** through May, you'd have "
    "**$3,654 by June**.\n\n$1,800 + (5 x $309) = $3,345? Wait, count months: December to "
    "June is six monthly deposits if you save December through May? Actually the calculation"
)
_SETTLED = "Six deposits from January through June: $1,800 + (6 x $309) = **$3,654** by June."


def _filtered_then(*calls: list[str]) -> tuple[Any, list[dict[str, Any]]]:
    """A model whose first call streams ``_SCRATCH`` and is cut by the provider's filter,
    then writes each of ``calls``."""
    seen: list[dict[str, Any]] = []
    plays = iter([None, *calls])

    async def stream_chat_completion(**kwargs: Any) -> AsyncIterator[str]:
        seen.append({**kwargs, "messages": list(kwargs["messages"])})
        tokens = next(plays)
        if tokens is None:
            yield _SCRATCH
            raise ModelUnavailableError.for_alias(kwargs["model_alias"], cause=CONTENT_FILTER)
        for token in tokens:
            yield token
        kwargs["stream_meta"]["model_alias"] = kwargs["model_alias"]

    return SimpleNamespace(stream_chat_completion=stream_chat_completion), seen


@pytest.mark.asyncio
async def test_a_reply_a_filter_cut_partway_is_taken_back_and_the_next_model_writes_it() -> None:
    """jordan#91 (round-2 chat test, 2026-12-06): OpenAI cut gpt-6-luna's reply where it had
    begun writing its scratch work, and the cut text was saved as the reply."""
    ctx = _context("how much should i have saved by june if im at 1800 now and put away 309")
    ctx.model, ctx.fallback_models = "everyday-chat", ["free-chat", "smart-chat"]
    llm, seen = _filtered_then([_SETTLED])
    statuses: list[str] = []

    async def on_status(phase: str, *_args: Any, **_kwargs: Any) -> None:
        statuses.append(phase)

    accum = StreamAccum()
    await _reply(ctx, llm, accum=accum, on_status=on_status)

    assert [call["model_alias"] for call in seen] == ["everyday-chat", "free-chat"]
    assert seen[1]["fallback_aliases"] == ["smart-chat"]
    assert accum.retracted == _SCRATCH
    assert accum.reply_text().strip() == _SETTLED
    assert "retract" in statuses
    assert accum.completion == "complete"


@pytest.mark.asyncio
async def test_with_no_other_model_the_same_one_is_asked_once_more() -> None:
    ctx = _context("how much by june")
    ctx.model, ctx.fallback_models = "everyday-chat", []
    llm, seen = _filtered_then([_SETTLED])
    accum = StreamAccum()
    await _reply(ctx, llm, accum=accum)
    assert [call["model_alias"] for call in seen] == ["everyday-chat", "everyday-chat"]
    assert accum.reply_text().strip() == _SETTLED


@pytest.mark.asyncio
async def test_a_second_cut_keeps_what_it_streamed() -> None:
    """Asked again once: the retry cut too ends the reply as any provider failure partway
    does (the pipeline saves what it streamed)."""
    ctx = _context("how much by june")
    ctx.model, ctx.fallback_models = "everyday-chat", ["free-chat"]
    seen: list[str] = []
    with pytest.raises(ModelUnavailableError):
        await _reply(ctx, _cut_by("content_filter", seen), accum=StreamAccum())
    assert seen == ["everyday-chat", "free-chat"]


@pytest.mark.asyncio
async def test_a_failure_partway_that_is_no_filter_is_not_asked_again() -> None:
    ctx = _context("how much by june")
    ctx.model, ctx.fallback_models = "everyday-chat", ["free-chat"]
    seen: list[str] = []
    with pytest.raises(ModelUnavailableError):
        await _reply(ctx, _cut_by("server", seen), accum=StreamAccum())
    assert seen == ["everyday-chat"]


def _cut_by(cause: str, seen: list[str]) -> Any:
    """A model every call of which streams ``_SCRATCH`` and then fails for ``cause``."""

    async def stream_chat_completion(**kwargs: Any) -> AsyncIterator[str]:
        seen.append(kwargs["model_alias"])
        yield _SCRATCH
        raise ModelUnavailableError.for_alias(kwargs["model_alias"], cause=cause)

    return SimpleNamespace(stream_chat_completion=stream_chat_completion)


@pytest.mark.asyncio
async def test_a_model_that_failed_this_turn_is_not_asked_after_the_cut() -> None:
    """free-chat failed to open, the gateway handed the reply to smart-chat and a filter cut
    it: the retry is smart-chat once more, never free-chat's failover again (review, #2882)."""
    from app.gateways.stream_signals import StreamAttempt

    ctx = _context("how much by june")
    ctx.model, ctx.fallback_models = "free-chat", ["smart-chat"]
    seen: list[str] = []
    plays = iter([True, False])

    async def stream_chat_completion(**kwargs: Any) -> AsyncIterator[str]:
        seen.append(kwargs["model_alias"])
        if next(plays):
            kwargs["attempts"].append(StreamAttempt("free-chat", failed=True, cause="server"))
            yield _SCRATCH
            raise ModelUnavailableError.for_alias("smart-chat", cause=CONTENT_FILTER)
        yield _SETTLED
        kwargs["stream_meta"]["model_alias"] = kwargs["model_alias"]

    accum = StreamAccum()
    await _reply(ctx, SimpleNamespace(stream_chat_completion=stream_chat_completion), accum=accum)
    assert seen == ["free-chat", "smart-chat"]
    assert accum.reply_text().strip() == _SETTLED


@pytest.mark.asyncio
async def test_the_answer_after_a_retrys_search_is_not_asked_a_third_time(
    web_search_tool: dict[str, Any],  # noqa: F811 - the fixture
    denial_check: AsyncMock,  # noqa: F811 - the fixture
) -> None:
    """A filter cut the first call; the retry searched; a filter cut the answer too: that
    cut ends the reply, no third call (review, #2882)."""
    ctx = _retry_context(tool=web_search_tool)
    ctx.model, ctx.fallback_models = "everyday-chat", ["free-chat"]
    ctx.reply_tools = [web_search_tool]
    seen: list[str] = []
    plays = iter(["cut", "search", "cut", "answer"])

    async def stream_chat_completion(**kwargs: Any) -> AsyncIterator[str]:
        seen.append(kwargs["model_alias"])
        play = next(plays)
        if play == "cut":
            yield _SCRATCH
            raise ModelUnavailableError.for_alias(kwargs["model_alias"], cause=CONTENT_FILTER)
        if play == "search":
            kwargs["tool_calls"].append(_SEARCH_CALL)
            kwargs["stream_meta"]["finish_reason"] = "tool_calls"
        else:
            yield _SETTLED
        kwargs["stream_meta"]["model_alias"] = kwargs["model_alias"]

    search = AsyncMock(return_value=([_HIT], ["q"]))
    with (
        patch("app.modules.web_search.tool.run_cached_search", search),
        pytest.raises(ModelUnavailableError),
    ):
        await _reply(ctx, SimpleNamespace(stream_chat_completion=stream_chat_completion))
    assert len(seen) == 3, seen
