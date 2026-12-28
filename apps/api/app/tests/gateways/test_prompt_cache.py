"""Prompt caching at the gateway: the stable system message is marked only for a model
that caches a marked prefix, and the provider's cached prompt tokens are counted."""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest
from litellm.llms.openrouter.chat.transformation import OpenrouterConfig

from app.core.config import Settings
from app.gateways import litellm_gateway, stream_usage
from app.gateways.prompt_cache import (
    EPHEMERAL,
    with_cache_breakpoint,
    with_instructions_breakpoint,
)
from app.models import model_catalog


def _tokens(usage: dict[str, int]) -> dict[str, int]:
    """The usage's token counts, without the cost charged beside them (``COST_KEYS``)."""
    return {key: value for key, value in usage.items() if key not in stream_usage.COST_KEYS}


_PROMPT = [
    {"role": "system", "content": "Stable instructions"},
    {"role": "system", "content": "Current local time: 9:00 AM"},
    {"role": "user", "content": "hi"},
]


def test_only_a_model_that_needs_the_mark_gets_it() -> None:
    marked = with_cache_breakpoint(_PROMPT, model_catalog.get("free-chat"))
    assert marked[0] == {
        "role": "system",
        "content": [{"type": "text", "text": "Stable instructions", "cache_control": EPHEMERAL}],
    }
    # The turn's own context and the user turn go as they were, after the mark.
    assert marked[1:] == _PROMPT[1:]
    # A provider that reuses an identical prefix by itself gets the prompt untouched.
    for alias in ("everyday-chat", "smart-chat", "tiebreak-model"):
        assert with_cache_breakpoint(_PROMPT, model_catalog.get(alias)) is _PROMPT


def test_the_prompt_itself_is_never_changed() -> None:
    prompt = [dict(message) for message in _PROMPT]
    with_cache_breakpoint(prompt, model_catalog.get("free-chat"))
    assert prompt == _PROMPT


@pytest.mark.parametrize(
    "messages",
    [
        # A lone system prompt holds the turn's own text: a mark would be a write per turn.
        [{"role": "system", "content": "everything"}, {"role": "user", "content": "hi"}],
        [{"role": "user", "content": "hi"}],
        [],
        # Already in parts (a caller's own format) or empty: left alone.
        [
            {"role": "system", "content": [{"type": "text", "text": "x"}]},
            {"role": "system", "content": "turn"},
        ],
        [{"role": "system", "content": ""}, {"role": "system", "content": "turn"}],
    ],
)
def test_no_mark_without_a_stable_message_before_the_turns(messages: list[dict[str, Any]]) -> None:
    assert with_cache_breakpoint(messages, model_catalog.get("free-chat")) is messages


_HISTORY = [
    {"role": "system", "content": "Stable instructions"},
    {"role": "system", "content": "This kind of turn's rules"},
    {"role": "user", "content": "first question"},
    {"role": "assistant", "content": "first answer"},
    {"role": "user", "content": "second question"},
    {"role": "assistant", "content": "second answer"},
    {"role": "system", "content": "Current local time: 9:00 AM"},
    {"role": "user", "content": "third question"},
]


def test_the_history_mark_goes_on_the_last_reply_before_the_turns_line() -> None:
    """The next turn repeats every message up to that reply until the chat's next fold."""
    marked = with_cache_breakpoint(_HISTORY, model_catalog.get("free-chat"), history=True)
    assert marked[0]["content"][0]["cache_control"] == EPHEMERAL
    assert marked[5] == {
        "role": "assistant",
        "content": [{"type": "text", "text": "second answer", "cache_control": EPHEMERAL}],
    }
    unmarked = [i for i in range(len(marked)) if i not in (0, 5)]
    assert [marked[i] for i in unmarked] == [_HISTORY[i] for i in unmarked]


def test_a_tool_rounds_second_call_keeps_the_history_mark() -> None:
    """The second call of a turn that searched ends with the round, not the turn's line;
    the mark stays on the reply the first call marked, so that call's cache is read."""
    second_call: list[dict[str, Any]] = [
        *_HISTORY,
        {"role": "assistant", "content": None, "tool_calls": [{"id": "1"}]},
        {"role": "tool", "tool_call_id": "1", "content": "results"},
        {"role": "system", "content": "Answer from the results."},
    ]
    marked = with_cache_breakpoint(second_call, model_catalog.get("free-chat"), history=True)
    assert marked[5]["content"][0]["cache_control"] == EPHEMERAL
    assert marked[8:] == second_call[8:]


def test_the_history_mark_is_on_by_default_and_marked_only_when_asked() -> None:
    # Measured on Claude through OpenRouter, the marks are read (2026-12-09); the gateway
    # marks the history only when the setting asks.
    marked = with_cache_breakpoint(_HISTORY, model_catalog.get("free-chat"))
    assert marked[1:] == _HISTORY[1:]
    assert Settings().prompt_cache_history_breakpoint_enabled is True


@pytest.mark.parametrize(
    "messages",
    [
        # A first turn: no reply yet.
        _PROMPT,
        # A prompt that does not end with the turn's line.
        _HISTORY[:-1],
    ],
)
def test_no_history_mark_without_a_reply_before_the_turns_line(
    messages: list[dict[str, Any]],
) -> None:
    marked = with_cache_breakpoint(messages, model_catalog.get("free-chat"), history=True)
    assert all(not isinstance(m["content"], list) for m in marked[1:])


def test_litellm_forwards_the_mark_to_openrouter_for_claude() -> None:
    route = model_catalog.get("free-chat")
    body = OpenrouterConfig().transform_request(
        model=route.model.removeprefix("openrouter/"),
        messages=with_cache_breakpoint(_PROMPT, route),  # type: ignore[arg-type]
        optional_params={},
        litellm_params={},
        headers={},
    )
    messages = body["messages"]
    assert isinstance(messages, list)
    assert messages[0]["content"][0]["cache_control"] == EPHEMERAL


class _OneChunk:
    def __init__(self, usage: Any = None) -> None:
        self.done = False
        self.usage = usage

    def __aiter__(self) -> _OneChunk:
        return self

    async def __anext__(self) -> Any:
        if self.done:
            raise StopAsyncIteration
        self.done = True
        delta = SimpleNamespace(content="Hello")
        return SimpleNamespace(
            choices=[SimpleNamespace(delta=delta, finish_reason="stop")], usage=self.usage
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "alias, enabled, marked",
    [("free-chat", True, True), ("free-chat", False, False), ("everyday-chat", True, False)],
)
async def test_the_stream_sends_the_mark_for_its_route(
    alias: str, enabled: bool, marked: bool
) -> None:
    settings = Settings(
        mock_llm_enabled=False,
        openrouter_api_key="sk-or-test",
        prompt_cache_breakpoints_enabled=enabled,
    )
    acompletion = AsyncMock(return_value=_OneChunk())
    with patch("app.gateways.provider_call.acompletion", acompletion):
        tokens = [
            token
            async for token in litellm_gateway._stream_chat_once(
                settings=settings, model_alias=alias, messages=_PROMPT, max_tokens=10
            )
        ]
    assert "".join(tokens) == "Hello"
    assert acompletion.await_args is not None
    sent = acompletion.await_args.kwargs["messages"]
    assert isinstance(sent[0]["content"], list) is marked
    assert sent[1:] == _PROMPT[1:]


@pytest.mark.asyncio
async def test_the_stream_marks_the_history_by_default() -> None:
    # The gateway passes the setting through: a Claude prompt's last reply goes marked under
    # the default settings (review of #2970).
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    acompletion = AsyncMock(return_value=_OneChunk())
    with patch("app.gateways.provider_call.acompletion", acompletion):
        _ = [
            token
            async for token in litellm_gateway._stream_chat_once(
                settings=settings, model_alias="free-chat", messages=_HISTORY, max_tokens=10
            )
        ]
    assert acompletion.await_args is not None
    sent = acompletion.await_args.kwargs["messages"]
    assert sent[5]["content"][0]["cache_control"] == EPHEMERAL
    assert sent[6:] == _HISTORY[6:]


def _sse(usage: dict[str, Any]) -> bytes:
    """OpenRouter's stream for a two-chunk reply, then its usage chunk."""
    base = {"id": "gen-1", "object": "chat.completion.chunk", "created": 1, "model": "m"}
    chunks = [
        {**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": "Hello"}}]},
        {
            **base,
            "choices": [{"index": 0, "delta": {"content": " there"}, "finish_reason": "stop"}],
        },
        {**base, "choices": [], "usage": usage},
    ]
    return "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in [*chunks, "[DONE]"]).encode()


_TOKENS = {"prompt_tokens": 5000, "completion_tokens": 40, "total_tokens": 5040}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "alias, enabled, usage, marked, counts",
    [
        (
            "free-chat",
            True,
            {
                **_TOKENS,
                "prompt_tokens_details": {"cached_tokens": 4096, "cache_write_tokens": 0},
                # What OpenRouter charged: the turn is charged it, not the catalog's price.
                "cost": 0.0031,
            },
            True,
            {"cached_input": 4096, stream_usage.COST: stream_usage.nano_usd(0.0031)},
        ),
        (
            "free-chat",
            True,
            {**_TOKENS, "prompt_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 4096}},
            True,
            {"cache_write": 4096},
        ),
        ("free-chat", False, _TOKENS, False, {}),
        (
            "everyday-chat",
            True,
            {**_TOKENS, "prompt_tokens_details": {"cached_tokens": 4096}},
            False,
            {"cached_input": 4096},
        ),
    ],
)
async def test_through_litellm_the_request_carries_the_mark_and_the_reply_its_cache_counts(
    alias: str, enabled: bool, usage: dict[str, Any], marked: bool, counts: dict[str, int]
) -> None:
    """The real LiteLLM path to OpenRouter, with only the HTTP layer faked."""
    sent: list[httpx.Request] = []

    async def send(_client: Any, request: httpx.Request, *_args: Any, **_kwargs: Any) -> Any:
        sent.append(request)
        stream = {"content-type": "text/event-stream"}
        return httpx.Response(200, headers=stream, content=_sse(usage), request=request)

    settings = Settings(
        mock_llm_enabled=False,
        openrouter_api_key="sk-or-test",
        prompt_cache_breakpoints_enabled=enabled,
    )
    totals: dict[str, int] = {}
    with patch.object(httpx.AsyncClient, "send", send):
        reply = [
            token
            async for token in litellm_gateway.stream_chat_completion(
                settings=settings, model_alias=alias, messages=_PROMPT, max_tokens=50, usage=totals
            )
        ]
    assert "".join(reply) == "Hello there"
    reported = {key: value for key, value in counts.items() if key == stream_usage.COST}
    assert _tokens(totals) == {"input": 5000, "output": 40, **_tokens(counts)}
    if reported:
        assert totals[stream_usage.COST] == reported[stream_usage.COST]
    (request,) = sent
    assert request.url.host == "openrouter.ai"
    body = json.loads(request.content)
    stable = {"type": "text", "text": "Stable instructions", "cache_control": EPHEMERAL}
    expected = [stable] if marked else "Stable instructions"
    assert body["messages"][0] == {"role": "system", "content": expected}
    assert body["messages"][1:] == _PROMPT[1:]


def _usage(**details: Any) -> SimpleNamespace:
    return SimpleNamespace(
        usage=SimpleNamespace(
            prompt_tokens=5000,
            completion_tokens=40,
            prompt_tokens_details=SimpleNamespace(**details) if details else None,
        )
    )


def test_cached_and_written_prompt_tokens_are_counted() -> None:
    usage: dict[str, int] = {}
    stream_usage.apply_usage(usage, _usage(cached_tokens=4096, cache_write_tokens=0))
    stream_usage.apply_usage(usage, _usage(cached_tokens=0, cache_write_tokens=4096))
    assert _tokens(usage) == {
        "input": 10_000,
        "output": 80,
        "cached_input": 4096,
        "cache_write": 4096,
    }


def test_a_provider_without_cache_details_adds_no_cache_counts() -> None:
    usage: dict[str, int] = {}
    stream_usage.apply_usage(usage, _usage())
    # A mock's attribute is not a count.
    stream_usage.apply_usage(
        usage,
        SimpleNamespace(
            usage=SimpleNamespace(
                prompt_tokens=1, completion_tokens=1, prompt_tokens_details=MagicMock()
            )
        ),
    )
    assert _tokens(usage) == {"input": 5001, "output": 41}


def test_a_kept_attempt_carries_its_cache_counts() -> None:
    usage = {"input": 10, "output": 2}
    stream_usage.merge_attempt_usage(usage, {"input": 5000, "output": 40, "cached_input": 4096})
    assert _tokens(usage) == {"input": 5010, "output": 42, "cached_input": 4096}


@pytest.mark.asyncio
async def test_the_streamed_reply_reports_the_cache_hit() -> None:
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    chunk_usage = SimpleNamespace(
        prompt_tokens=5000,
        completion_tokens=40,
        prompt_tokens_details=SimpleNamespace(cached_tokens=4096, cache_write_tokens=None),
    )
    usage: dict[str, int] = {}
    with patch(
        "app.gateways.provider_call.acompletion", AsyncMock(return_value=_OneChunk(chunk_usage))
    ):
        async for _ in litellm_gateway.stream_chat_completion(
            settings=settings,
            model_alias="free-chat",
            messages=_PROMPT,
            max_tokens=10,
            usage=usage,
        ):
            pass
    assert _tokens(usage) == {"input": 5000, "output": 40, "cached_input": 4096}


def test_the_turn_cost_line_shows_the_cache(caplog: pytest.LogCaptureFixture) -> None:
    from app.modules.chat.turn_settle import _log_turn_cost, _turn_charge

    ctx = SimpleNamespace(user_id=uuid4(), model="free-chat", prompt_messages=[])
    usage = {
        "input": 5000,
        "output": 40,
        "cached_input": 4096,
        "cache_write": 12,
        stream_usage.SIDE_CACHE: 700,
        stream_usage.SIDE_INPUT: 900,
    }
    with caplog.at_level(logging.INFO, logger="app.modules.chat.turn_settle"):
        _log_turn_cost(ctx, _turn_charge(ctx, "Hello", usage))  # type: ignore[arg-type]
    assert "input_tokens=5000 output_tokens=40" in caplog.text
    assert (
        "cached_input_tokens=4096 cache_write_tokens=12 side_cache_tokens=700 "
        "side_input_tokens=900" in caplog.text
    )
    # No call reported a cost: the whole turn was priced from the catalog.
    assert "cost_usd=0.000520 catalog_cost_usd=0.000520 cost_estimated_calls=1" in caplog.text


def test_the_turn_is_charged_what_the_provider_reported(caplog: pytest.LogCaptureFixture) -> None:
    """A turn's calls that reported ``usage.cost`` are charged that, not the catalog's
    price: the endpoint OpenRouter picked may cost several times the catalog's."""
    from app.gateways.stream_usage import COST, nano_usd
    from app.modules.chat.turn_settle import _log_turn_cost, _turn_charge

    ctx = SimpleNamespace(user_id=uuid4(), model="free-chat", prompt_messages=[])
    usage = {"input": 5000, "output": 40, COST: nano_usd(0.0021)}
    charge = _turn_charge(ctx, "Hello", usage)  # type: ignore[arg-type]
    assert charge.est_cost == pytest.approx(0.0021)
    with caplog.at_level(logging.INFO, logger="app.modules.chat.turn_settle"):
        _log_turn_cost(ctx, charge)  # type: ignore[arg-type]
    assert "cost_usd=0.002100 catalog_cost_usd=0.000520 cost_estimated_calls=0" in caplog.text


async def test_the_turn_logs_its_calls_catalog_price_and_its_whole_cost(
    caplog: pytest.LogCaptureFixture, model_spend_redis
) -> None:
    """#3146 review: the catalog cost is the calls' own (``CATALOG``), not every token at the
    reply model's rate; and the turn's cost holds its read and side readers (the turn's
    spend), which ``usage_daily`` adds, with no token of theirs on the quota."""
    import asyncio

    from app.core import turn_spend
    from app.gateways import llm_spend
    from app.gateways.stream_usage import CATALOG, COST, nano_usd
    from app.modules.chat.turn_settle import _log_turn_cost, _turn_charge

    ctx = SimpleNamespace(user_id=uuid4(), model="free-chat", prompt_messages=[])
    usage = {"input": 5000, "output": 40, COST: nano_usd(0.00108), CATALOG: nano_usd(0.00108)}

    async def settle() -> Any:  # a task of its own: the turn's spend ends with it
        turn_spend.begin_turn_spend()
        llm_spend.meter_reported_cost("decider", 0.00076)
        llm_spend.meter_reported_cost("free-chat", 0.00108)
        return _turn_charge(ctx, "Hello", usage)  # type: ignore[arg-type]

    charge = await asyncio.create_task(settle())
    assert turn_spend.turn_spend_usd() is None
    with caplog.at_level(logging.INFO, logger="app.modules.chat.turn_settle"):
        _log_turn_cost(ctx, charge)  # type: ignore[arg-type]
    assert "cost_usd=0.001080 catalog_cost_usd=0.001080" in caplog.text
    assert "turn_cost_usd=0.001840" in caplog.text
    assert charge.turn_cost == pytest.approx(0.00184)
    assert (charge.input_tokens, charge.output_tokens) == (5000, 40)


def test_a_turn_with_one_catalog_priced_call_logs_it(caplog: pytest.LogCaptureFixture) -> None:
    """A reported reply and a read that reported none: one call priced from the catalog,
    so the turn is left out of ``context_cache_eval logs``' drift."""
    from app.gateways.stream_usage import COST, ESTIMATED, nano_usd
    from app.modules.chat.turn_settle import _log_turn_cost, _turn_charge

    ctx = SimpleNamespace(user_id=uuid4(), model="free-chat", prompt_messages=[])
    usage = {"input": 5000, "output": 40, COST: nano_usd(0.0021), ESTIMATED: 1}
    with caplog.at_level(logging.INFO, logger="app.modules.chat.turn_settle"):
        _log_turn_cost(ctx, _turn_charge(ctx, "Hello", usage))  # type: ignore[arg-type]
    assert "cost_estimated_calls=1" in caplog.text


def test_a_turn_with_no_model_call_logs_no_estimated_call(caplog: pytest.LogCaptureFixture) -> None:
    """An instant reply (``record_instant_usage``: no tokens, no cost) made no call, so none
    was priced from the catalog (#3146 review)."""
    from app.modules.chat.turn_settle import _log_turn_cost, _turn_charge

    ctx = SimpleNamespace(user_id=uuid4(), model="free-chat", prompt_messages=[])
    with caplog.at_level(logging.INFO, logger="app.modules.chat.turn_settle"):
        _log_turn_cost(ctx, _turn_charge(ctx, "", {"input": 0, "output": 0}))  # type: ignore[arg-type]
    assert "cost_estimated_calls=0" in caplog.text


def test_a_tool_call_message_with_no_content_is_counted_as_empty() -> None:
    """A tool call's assistant message carries content None; the turn's charge must not crash
    on it, or the turn is never saved (test_turn_whole_trips on PR #2548)."""
    from app.modules.chat.turn_settle import _turn_charge

    messages = [
        {"role": "user", "content": "where is the Eiffel Tower?"},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "1"}]},
        {"role": "tool", "content": "Paris"},
    ]
    ctx = SimpleNamespace(user_id=uuid4(), model="free-chat", prompt_messages=messages)
    charge = _turn_charge(ctx, "In Paris.", {"input": 100, "output": 5})  # type: ignore[arg-type]
    assert charge.input_tokens == 100 and charge.est_prompt_tokens > 0


# ── one-shot reads and tool selection ────────────────────────────────────────

_READ = [
    {"role": "system", "content": "Write the word problem down as JSON: ..."},
    {"role": "user", "content": "Ana has 3 apples and buys 4 more."},
]


def test_a_reads_fixed_instructions_are_marked_for_a_model_that_needs_the_mark() -> None:
    """A one-shot read's instructions are the same for every turn and every user: marked,
    the next call of that read on Claude reads them from the cache."""
    marked = with_instructions_breakpoint(_READ, model_catalog.get("free-chat"))
    assert marked[0]["content"] == [
        {"type": "text", "text": _READ[0]["content"], "cache_control": EPHEMERAL}
    ]
    assert marked[1:] == _READ[1:]
    for alias in ("everyday-chat", "smart-chat", "tiebreak-model"):
        assert with_instructions_breakpoint(_READ, model_catalog.get(alias)) is _READ
    assert (
        with_instructions_breakpoint(_READ, model_catalog.get("free-chat"), enabled=False) is _READ
    )


@pytest.mark.parametrize(
    "messages",
    [
        [{"role": "user", "content": "x"}],
        [{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}],
        _PROMPT,  # a chat prompt: its stable message is ``with_cache_breakpoint``'s
    ],
)
def test_only_instructions_before_the_read_text_are_marked(messages: list[dict[str, Any]]) -> None:
    assert with_instructions_breakpoint(messages, model_catalog.get("free-chat")) is messages


@pytest.mark.parametrize(
    "alias, breakpoints, fixed, marked",
    [
        ("free-chat", True, True, True),
        ("memory-model", True, True, False),
        # The kill switch reaches the read too.
        ("free-chat", False, True, False),
        # A read whose system message is this call's own text is never marked.
        ("free-chat", True, False, False),
    ],
)
async def test_a_structured_read_sends_its_instructions_marked(
    alias: str, breakpoints: bool, fixed: bool, marked: bool
) -> None:
    from app.gateways.structured_completion import complete_structured
    from app.models.schemas import ConversationReference

    message = SimpleNamespace(content='{"chat_id": null}')
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason="stop")],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=2),
    )
    acompletion = AsyncMock(return_value=response)
    settings = Settings(
        mock_llm_enabled=False,
        openrouter_api_key="sk-or-test",
        prompt_cache_breakpoints_enabled=breakpoints,
    )
    with patch("app.gateways.provider_call.acompletion", acompletion):
        await complete_structured(
            settings=settings,
            model_alias=alias,
            messages=_READ,
            schema=ConversationReference,
            fixed_instructions=fixed,
        )
    assert acompletion.await_args is not None
    sent = acompletion.await_args.kwargs["messages"]
    assert isinstance(sent[0]["content"], list) is marked
    assert sent[1:] == _READ[1:]


async def test_a_structured_read_with_no_reported_cost_prices_the_turn_at_the_catalog() -> None:
    """A read whose response reports no cost still prices the turn's ``usage``: else
    finalize, which prices a turn by its reported cost when any call reported one, would
    leave this read out."""
    from app.gateways.structured_completion import complete_structured
    from app.models.schemas import ConversationReference

    message = SimpleNamespace(content='{"chat_id": null}')
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason="stop")],
        usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=200),
    )
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    usage: dict[str, int] = {}
    with patch("app.gateways.provider_call.acompletion", AsyncMock(return_value=response)):
        await complete_structured(
            settings=settings,
            model_alias="free-chat",
            messages=_READ,
            schema=ConversationReference,
            usage=usage,
        )
    catalog = model_catalog.estimate_cost_usd("free-chat", input_tokens=1000, output_tokens=200)
    assert catalog
    assert usage[stream_usage.COST] == stream_usage.nano_usd(catalog)
    assert usage[stream_usage.ESTIMATED] == 1


@pytest.mark.parametrize("breakpoints", [True, False])
async def test_a_tool_selection_sends_the_chat_prompt_marked(breakpoints: bool) -> None:
    """Tool selection sends the turn's own chat prompt: on Claude its stable message is
    marked as the reply's is (unless the kill switch is off), and its own instruction
    follows unmarked."""
    from app.gateways.tool_completion import NO_TOOL_NAME, complete_with_tools

    call = {"id": "c1", "type": "function", "function": {"name": NO_TOOL_NAME, "arguments": "{}"}}
    message = SimpleNamespace(content=None, tool_calls=[call])
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason="tool_calls")],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=2),
    )
    acompletion = AsyncMock(return_value=response)
    settings = Settings(
        mock_llm_enabled=False,
        openrouter_api_key="sk-or-test",
        prompt_cache_breakpoints_enabled=breakpoints,
    )
    with patch("app.gateways.provider_call.acompletion", acompletion):
        await complete_with_tools(
            settings=settings, model_alias="free-chat", messages=_PROMPT, tools=[], max_tokens=8
        )
    assert acompletion.await_args is not None
    sent = acompletion.await_args.kwargs["messages"]
    if breakpoints:
        assert sent[0]["content"][0]["cache_control"] == EPHEMERAL
    else:
        assert sent[0] == _PROMPT[0]
    assert sent[1:3] == _PROMPT[1:]
    assert sent[-1]["role"] == "system" and isinstance(sent[-1]["content"], str)


async def test_a_tool_selection_leaves_the_history_unmarked() -> None:
    """The selection offers other tools than the reply, so a history mark there would pay
    the cache write for a prefix the reply never reads."""
    from app.gateways.tool_completion import NO_TOOL_NAME, complete_with_tools

    call = {"id": "c1", "type": "function", "function": {"name": NO_TOOL_NAME, "arguments": "{}"}}
    message = SimpleNamespace(content=None, tool_calls=[call])
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason="tool_calls")],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=2),
    )
    acompletion = AsyncMock(return_value=response)
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    history = [
        *_PROMPT[:2],
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "an earlier reply"},
        {"role": "user", "content": "hi"},
    ]
    with patch("app.gateways.provider_call.acompletion", acompletion):
        await complete_with_tools(
            settings=settings, model_alias="free-chat", messages=history, tools=[], max_tokens=8
        )
    assert acompletion.await_args is not None
    sent = acompletion.await_args.kwargs["messages"]
    assert sent[0]["content"][0]["cache_control"] == EPHEMERAL
    assert sent[1:5] == history[1:]
    assert isinstance(sent[-1]["content"], str)


def test_the_turns_log_names_the_replys_own_charge(caplog: pytest.LogCaptureFixture) -> None:
    """#3146 review: a free-chat reply's claim check (another model) blended into the
    turn's charge and catalog price; the reply's own are logged beside them."""
    from app.gateways.stream_usage import (
        CATALOG,
        COST,
        ESTIMATED,
        SIDE_CATALOG,
        SIDE_COST,
        SIDE_ESTIMATED,
        nano_usd,
    )
    from app.modules.chat.turn_settle import _log_turn_cost, _turn_charge

    ctx = SimpleNamespace(user_id=uuid4(), model="free-chat", prompt_messages=[])
    usage = {
        "input": 5000,
        "output": 40,
        COST: nano_usd(0.003),
        CATALOG: nano_usd(0.0015),
        ESTIMATED: 1,
        SIDE_COST: nano_usd(0.002),
        SIDE_CATALOG: nano_usd(0.001),
        SIDE_ESTIMATED: 1,
    }
    with caplog.at_level(logging.INFO, logger="app.modules.chat.turn_settle"):
        _log_turn_cost(ctx, _turn_charge(ctx, "Hello", usage))  # type: ignore[arg-type]
    assert (
        "reply_cost_usd=0.001000 reply_catalog_cost_usd=0.000500 reply_estimated_calls=0"
    ) in caplog.text
