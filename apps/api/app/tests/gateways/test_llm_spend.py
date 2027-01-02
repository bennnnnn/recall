"""Every model call adds its cost to the global spend counter, at its own model's price.

Embeddings, OCR, memory, titles, suggestions, compression and follow-ups used
to spend without counting, so ``DAILY_GLOBAL_SPEND_USD`` saw a fraction of the
day. A chat turn's tool rounds and its reply's stream were left to finalize, which
priced them all at the reply model's rate and never ran for a turn that saved no
reply (security review, 2026-11-25): the gateway meters them too.
"""

from collections.abc import AsyncGenerator
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core import turn_spend
from app.core.background_tasks import drain_background_tasks
from app.core.config import Settings
from app.core.spend_counter import get_global_spend_micro_usd, usd_to_micro_usd
from app.gateways import embedding_gateway, litellm_gateway, llm_spend, provider_call
from app.gateways.stream_usage import (
    CATALOG,
    COST,
    COST_KEYS,
    ESTIMATED,
    SIDE_CACHE,
    SIDE_CATALOG,
    SIDE_COST,
    SIDE_INPUT,
    nano_usd,
)
from app.gateways.tool_completion import NO_TOOL_NAME
from app.models.model_catalog import estimate_cost_usd
from app.models.schemas import ConversationReference


def _tokens(usage: dict[str, int]) -> dict[str, int]:
    """The usage's token counts, without the cost charged beside them (``COST_KEYS``)."""
    return {key: value for key, value in usage.items() if key not in COST_KEYS}


_SETTINGS = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")


def _usage(prompt: Any, completion: Any) -> SimpleNamespace:
    return SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion)


def _completion(content: str, *, prompt: int = 1_000, completion: int = 200) -> SimpleNamespace:
    message = SimpleNamespace(content=content, tool_calls=None)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason="stop")],
        usage=_usage(prompt, completion),
    )


def _cost(alias: str, prompt: int, completion: int) -> int:
    usd = estimate_cost_usd(alias, input_tokens=prompt, output_tokens=completion)
    assert usd, f"{alias} has catalog prices"
    return usd_to_micro_usd(usd)


async def _metered(model_spend_redis) -> int:
    await drain_background_tasks(timeout_seconds=2)
    return await get_global_spend_micro_usd(model_spend_redis)


@pytest.mark.parametrize(
    "alias, response, expected_usd",
    [
        ("memory-model", _completion("{}", prompt=1_000_000, completion=0), 0.10),
        ("title-model", _completion("t", prompt=0, completion=1_000_000), 0.30),
        ("vision-chat", _completion("t", prompt=500_000, completion=500_000), 0.1875),
        ("fallback-memory-model", _completion("t", prompt=1_000_000, completion=0), 0.10),
        ("fallback-vision-model", _completion("t", prompt=0, completion=1_000_000), 0.50),
        ("embedding-model", SimpleNamespace(usage=_usage(1_000_000, None)), 0.02),
        ("no-such-alias", _completion("t"), 0.0),
        ("memory-model", SimpleNamespace(usage=None), 0.0),
        ("memory-model", MagicMock(), 0.0),  # a test double reports no real tokens
        ("memory-model", SimpleNamespace(usage=_usage(True, -5)), 0.0),
        ("memory-model", None, 0.0),
    ],
)
def test_response_cost_usd_prices_reported_tokens(
    alias: str, response: object, expected_usd: float
) -> None:
    assert llm_spend.response_cost_usd(alias, response) == pytest.approx(expected_usd)


async def test_meter_model_call_adds_to_todays_spend(model_spend_redis) -> None:
    llm_spend.meter_model_call("memory-model", _completion("{}"))
    llm_spend.meter_model_call("memory-model", _completion("{}"))

    assert await _metered(model_spend_redis) == 2 * _cost("memory-model", 1_000, 200)


async def test_meter_model_call_never_fails_the_call(model_spend_redis) -> None:
    broken = AsyncMock(side_effect=ConnectionError("redis down"))
    with patch.object(llm_spend, "record_global_spend", broken):
        llm_spend.meter_model_call("memory-model", _completion("{}"))
        await drain_background_tasks(timeout_seconds=2)

    broken.assert_awaited_once()


async def _complete_text() -> None:
    await litellm_gateway.complete_text(
        settings=_SETTINGS,
        model_alias="title-model",
        messages=[{"role": "user", "content": "x"}],
    )


async def _complete_structured() -> None:
    await litellm_gateway.complete_structured(
        settings=_SETTINGS,
        model_alias="memory-model",
        messages=[{"role": "user", "content": "x"}],
        schema=ConversationReference,
    )


async def _vision() -> None:
    await litellm_gateway.vision_completion(
        settings=_SETTINGS,
        model_alias="vision-chat",
        messages=[{"role": "user", "content": "x"}],
        max_tokens=64,
    )


@pytest.mark.parametrize(
    "call, alias",
    [
        (_complete_text, "title-model"),  # titles, compression
        (_complete_structured, "memory-model"),  # memory, suggestions, follow-ups, classifiers
        (_vision, "vision-chat"),  # scanned-PDF OCR, scan reads
    ],
)
async def test_gateway_completions_are_metered(model_spend_redis, call, alias: str) -> None:
    response = _completion('{"needs_search": false}')
    with patch.object(provider_call, "acompletion", AsyncMock(return_value=response)):
        await call()

    assert await _metered(model_spend_redis) == _cost(alias, 1_000, 200)


async def test_embeddings_are_metered(model_spend_redis) -> None:
    response = SimpleNamespace(
        data=[{"embedding": [0.1] * 8}], usage=SimpleNamespace(prompt_tokens=40_000)
    )
    with patch.object(embedding_gateway, "aembedding", AsyncMock(return_value=response)):
        vec = await embedding_gateway.embed_text(_SETTINGS, "remember this")

    assert vec == [0.1] * 8
    assert await _metered(model_spend_redis) == _cost("embedding-model", 40_000, 0)


async def test_a_chat_turns_tool_round_is_metered_at_the_selectors_price(model_spend_redis) -> None:
    """A selection round counts toward global spend as it runs, at the selector's own price
    (not the reply model's), whether or not the turn then saves a reply. The turn's usage
    still gets its tokens: the user's quota is finalize's."""
    call = {
        "id": "c1",
        "type": "function",
        "function": {"name": NO_TOOL_NAME, "arguments": "{}"},
    }
    message = SimpleNamespace(content=None, tool_calls=[call])
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason="tool_calls")],
        usage=_usage(3_000, 40),
    )
    usage: dict[str, int] = {}
    with patch.object(provider_call, "acompletion", AsyncMock(return_value=response)):
        await litellm_gateway.complete_with_tools(
            settings=_SETTINGS,
            model_alias="free-chat",
            messages=[{"role": "user", "content": "x"}],
            tools=[],
            max_tokens=64,
            usage=usage,
        )

    assert _tokens(usage) == {"input": 3_000, "output": 40, SIDE_INPUT: 3_000}
    assert await _metered(model_spend_redis) == _cost("free-chat", 3_000, 40)


# ── stream attempts ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "usage, prompt_chars, cause, tokens",
    [
        ({"input": 2_000, "output": 30}, 400, "cap", (2_000, 30)),  # reported usage wins
        ({"input": 2_000}, 400, "server", (2_000, 0)),  # reported, whatever the cause
        ({}, 4_000, "cap", (1_000, 0)),  # ran, no usage: the prompt's estimate
        ({}, 4_000, "empty", (1_000, 0)),
        ({}, 4_000, "timeout", (1_000, 0)),
        ({}, 4_000, None, (1_000, 0)),  # stopped before its text
        ({"input": 2_000, "output": 30}, 400, None, (2_000, 30)),  # a reply kept, reported
        ({}, 4_000, "request", None),  # refused: nothing ran
        ({}, 4_000, "rate_limit", None),
        ({}, 4_000, "connection", None),
        ({}, 4_000, "server", None),
        ({}, 4_000, "content_filter", None),  # a filter's 403 is not charged
    ],
)
def test_stream_attempt_billed_tokens(
    usage: dict[str, int], prompt_chars: int, cause: str | None, tokens: tuple[int, int] | None
) -> None:
    assert llm_spend.billed_tokens(usage, prompt_chars, cause) == tokens


def _delta_chunk(content: str | None, usage: SimpleNamespace | None = None) -> SimpleNamespace:
    delta = SimpleNamespace(content=content, reasoning_content=None, tool_calls=None)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason=None)], usage=usage)


class _Stream:
    def __init__(self, chunks: list[SimpleNamespace], error: Exception | None = None) -> None:
        self._chunks = list(chunks)
        self._error = error

    def __aiter__(self) -> "_Stream":
        return self

    async def __anext__(self) -> SimpleNamespace:
        if self._chunks:
            return self._chunks.pop(0)
        if self._error is not None:
            raise self._error
        raise StopAsyncIteration


async def _stream_reply(providers: list[Any], usage: dict[str, int]) -> str:
    fake = AsyncMock(side_effect=providers)
    with patch.object(provider_call, "acompletion", fake):
        tokens = [
            token
            async for token in litellm_gateway.stream_chat_completion(
                settings=_SETTINGS,
                model_alias="smart-chat",
                messages=[{"role": "user", "content": "x" * 4_000}],
                max_tokens=50,
                usage=usage,
                fallback_aliases=["free-chat"],
            )
        ]
    return "".join(tokens)


async def test_every_stream_attempt_counts_toward_global_spend(model_spend_redis) -> None:
    """The first model answered only whitespace (with usage), the backup answered: the
    user is charged the backup alone, global spend gets both, each at its own price."""
    empty = _Stream([_delta_chunk("  "), _delta_chunk(None, _usage(5_000, 7))])
    answered = _Stream([_delta_chunk("Hello."), _delta_chunk(None, _usage(4_000, 3))])
    usage: dict[str, int] = {}

    assert await _stream_reply([empty, answered], usage) == "Hello."

    assert _tokens(usage) == {"input": 4_000, "output": 3}  # the user's quota: the kept attempt
    assert await _metered(model_spend_redis) == _cost("smart-chat", 5_000, 7) + _cost(
        "free-chat", 4_000, 3
    )


async def test_a_discarded_attempts_reported_cost_stays_out_of_the_turns_usage(
    model_spend_redis,
) -> None:
    """Global spend gets both attempts' reported costs; the turn's usage, which finalize adds
    to ``usage_daily.est_cost_usd``, holds only the kept attempt's."""
    empty_usage = SimpleNamespace(prompt_tokens=5_000, completion_tokens=7, cost=0.0042)
    kept_usage = SimpleNamespace(prompt_tokens=4_000, completion_tokens=3, cost=0.0031)
    empty = _Stream([_delta_chunk("  "), _delta_chunk(None, empty_usage)])
    answered = _Stream([_delta_chunk("Hello."), _delta_chunk(None, kept_usage)])
    usage: dict[str, int] = {}

    assert await _stream_reply([empty, answered], usage) == "Hello."

    assert usage[COST] == nano_usd(0.0031)
    assert usage.get(ESTIMATED, 0) == 0
    assert await _metered(model_spend_redis) == pytest.approx(4_200 + 3_100, abs=1)


async def test_an_attempt_without_usage_counts_its_prompt_and_text(model_spend_redis) -> None:
    empty = _Stream([_delta_chunk("   ")])  # ran, ended with no text and no usage
    answered = _Stream([_delta_chunk("Hello, world")])  # 12 characters: 3 tokens
    usage: dict[str, int] = {}

    assert await _stream_reply([empty, answered], usage) == "Hello, world"
    # The kept attempt reported no cost: priced from the catalog, and counted so.
    assert usage[ESTIMATED] == 1

    # Each call rounds up to a micro-dollar on its own.
    expected = _cost("smart-chat", 1_000, 0) + _cost("free-chat", 1_000, 3)
    assert await _metered(model_spend_redis) == pytest.approx(expected, abs=1)


async def test_a_refused_attempt_adds_nothing(model_spend_redis) -> None:
    refused = type("BadRequest", (Exception,), {"status_code": 400})("bad request")
    answered = _Stream([_delta_chunk("Hello."), _delta_chunk(None, _usage(4_000, 3))])

    assert await _stream_reply([refused, answered], {}) == "Hello."

    assert await _metered(model_spend_redis) == _cost("free-chat", 4_000, 3)


async def test_a_reply_cut_off_after_its_text_is_metered(model_spend_redis) -> None:
    text = "The answer is 4. " * 40  # past any think hold: the reply has started
    broken = _Stream([_delta_chunk(text, _usage(5_000, 2))], error=RuntimeError("reset"))
    usage: dict[str, int] = {}

    with pytest.raises(litellm_gateway.ModelUnavailableError):
        await _stream_reply([broken], usage)

    assert _tokens(usage) == {"input": 5_000, "output": 2}  # the user's quota: finalize's
    assert await _metered(model_spend_redis) == _cost("smart-chat", 5_000, 2)


async def _stop_after_first_chunk(usage: dict[str, int], text: str) -> str:
    """Stream ``text`` then more, and stop (close the stream) after the first piece."""
    stream = _Stream([_delta_chunk(text), _delta_chunk("y" * 400)])
    with patch.object(provider_call, "acompletion", AsyncMock(return_value=stream)):
        tokens = cast(
            AsyncGenerator[str],
            litellm_gateway.stream_chat_completion(
                settings=_SETTINGS,
                model_alias="smart-chat",
                messages=[{"role": "user", "content": "x" * 4_000}],
                max_tokens=50,
                usage=usage,
            ),
        )
        first = await anext(tokens)
        await tokens.aclose()  # the Stop
    return first


async def test_a_reply_stopped_mid_stream_is_metered_and_charged_from_its_text(
    model_spend_redis,
) -> None:
    """A Stop ends the stream before the provider's usage chunk: the prompt and the text it
    streamed are what it billed. Global spend counts it, and the reply's usage gets it, so
    the user is charged what the stream sent whatever count the client gives (``0``, ``1``:
    security review, 2026-11-25)."""
    usage: dict[str, int] = {}
    sent = await _stop_after_first_chunk(usage, "x" * 400)

    # The prompt, and the text the client was sent (a few characters may be held back).
    assert _tokens(usage) == {"input": 1_000, "output": len(sent) // 4}
    assert usage["output"] >= 90
    metered = await _metered(model_spend_redis)
    assert metered == _cost("smart-chat", 1_000, usage["output"])


async def test_a_stopped_answer_adds_its_own_output_to_the_turns_earlier_calls() -> None:
    """A turn's usage holds its earlier calls (a search round, a tool selection): a stopped
    answering stream adds its own bill to them, never only fills what they left unset."""
    usage = {"input": 2_000, "output": 7}
    sent = await _stop_after_first_chunk(usage, "z" * 3_000)

    assert _tokens(usage) == {"input": 3_000, "output": 7 + len(sent) // 4}
    assert usage["output"] >= 7 + 700


async def test_stream_calls_disable_litellm_and_sdk_retries() -> None:
    fake = AsyncMock(return_value=_Stream([_delta_chunk("Hi.")]))
    with patch.object(provider_call, "acompletion", fake):
        tokens = [
            token
            async for token in litellm_gateway.stream_chat_completion(
                settings=_SETTINGS,
                model_alias="free-chat",
                messages=[{"role": "user", "content": "x"}],
                max_tokens=50,
            )
        ]
    assert tokens == ["Hi."]
    assert fake.await_args is not None
    kwargs = fake.await_args.kwargs
    assert (kwargs["num_retries"], kwargs["max_retries"]) == (0, 0)


@pytest.mark.parametrize("call", [_complete_text, _complete_structured, _vision])
async def test_completion_calls_disable_litellm_and_sdk_retries(model_spend_redis, call) -> None:
    fake = AsyncMock(return_value=_completion('{"needs_search": false}'))
    with patch.object(provider_call, "acompletion", fake):
        await call()
    assert fake.await_args is not None
    kwargs = fake.await_args.kwargs
    assert (kwargs["num_retries"], kwargs["max_retries"]) == (0, 0)


# ── what the provider reported it charged ────────────────────────────────────


def _charged(response: SimpleNamespace, cost: Any) -> SimpleNamespace:
    response.usage.cost = cost
    return response


def test_a_reported_cost_is_used_over_the_catalog_price() -> None:
    """OpenRouter's ``usage.cost`` is what the serving endpoint charged, its cache reads and
    writes included: DeepSeek's fastest endpoints cost four times its catalog price
    (2026-12-19). A cost that is no number, or below nothing, is not one: the catalog prices
    that call (a negative cost once read as a free call)."""
    response = _completion("t", prompt=1_000, completion=200)
    catalog = llm_spend.response_cost_usd("smart-chat", response)
    assert llm_spend.response_cost_usd("smart-chat", _charged(response, 0.0042)) == 0.0042
    assert llm_spend.response_cost_usd("smart-chat", _charged(response, 0.0)) == 0.0
    for broken in (None, True, "0.1", float("nan"), -0.0042):
        assert llm_spend.response_cost_usd("smart-chat", _charged(response, broken)) == catalog


async def test_a_reported_cost_is_metered_and_charged_to_the_turn(model_spend_redis) -> None:
    usage: dict[str, int] = {}
    response = _charged(_completion("{}", prompt=1_000, completion=200), 0.0042)
    llm_spend.charge_response("memory-model", response, usage)

    catalog = estimate_cost_usd("memory-model", input_tokens=1_000, output_tokens=200) or 0.0
    assert usage == {
        "input": 1_000,
        "output": 200,
        SIDE_INPUT: 1_000,
        COST: nano_usd(0.0042),
        CATALOG: nano_usd(catalog),
        SIDE_COST: nano_usd(0.0042),
        SIDE_CATALOG: nano_usd(catalog),
    }
    assert await _metered(model_spend_redis) == usd_to_micro_usd(0.0042)


async def test_each_call_is_priced_from_the_catalog_at_its_own_models_rate(
    model_spend_redis,
) -> None:
    """#3146 review: a Claude tool round beside a DeepSeek reply was priced at DeepSeek's
    rate, so the drift ratio showed a 16 % saving that never happened."""
    usage: dict[str, int] = {}
    llm_spend.charge_response("fallback-memory-model", _completion("{}"), usage)
    llm_spend.charge_response("smart-chat", _completion("{}"), usage)

    def catalog(alias: str) -> int:
        return nano_usd(estimate_cost_usd(alias, input_tokens=1_000, output_tokens=200) or 0.0)

    assert usage[CATALOG] == catalog("fallback-memory-model") + catalog("smart-chat")
    assert usage[CATALOG] != 2 * catalog("smart-chat")


async def test_a_traced_turn_opens_its_own_spend(model_spend_redis) -> None:
    """#3146 review: the turn's stream (``traced_turn``) opens the spend its calls add to, so
    the read and side readers reach ``turn_cost_usd``; each turn starts from nothing."""
    from collections.abc import AsyncIterator

    from app.modules.chat.turn_trace import traced_turn

    @traced_turn("new")
    async def stream() -> AsyncIterator[str]:
        llm_spend.meter_reported_cost("decider", 0.0002)
        llm_spend.meter_reported_cost("smart-chat", 0.003)
        yield f"{turn_spend.turn_spend_usd():.4f}"

    assert [token async for token in stream()] == ["0.0032"]
    assert [token async for token in stream()] == ["0.0032"]


async def test_a_side_calls_cache_is_kept_apart_from_the_replys(
    model_spend_redis, caplog: pytest.LogCaptureFixture
) -> None:
    """#3146 review: a Claude tool selection's cache counts landed in the turn's
    ``cached_input``, logged under the reply's model (DeepSeek), so its cache rate and its
    price drift read Claude's. A whole response is never the reply: its cache tokens are
    the turn's ``side_cache_tokens``, and a ``call_cache`` line names its own model."""
    import logging

    response = _charged(_completion("{}"), 0.002)
    response.usage.prompt_tokens_details = SimpleNamespace(cached_tokens=900, cache_write_tokens=50)
    usage: dict[str, int] = {"cached_input": 4_000}  # the reply's own
    with caplog.at_level(logging.INFO, logger="app.gateways.llm_spend"):
        llm_spend.charge_response("free-chat", response, usage)

    assert usage["cached_input"] == 4_000
    assert "cache_write" not in usage
    assert usage[SIDE_CACHE] == 950
    # Its input is the turn's for the quota, and the side calls' share is kept apart.
    assert usage[SIDE_INPUT] == 1_000
    assert usage["input"] == 1_000 and usage[COST] == nano_usd(0.002)
    assert (
        "call_cache model=free-chat input_tokens=1000 cached_input_tokens=900 cache_write_tokens=50"
    ) in caplog.text


async def test_a_side_call_that_missed_the_cache_still_logs_its_input(
    model_spend_redis, caplog: pytest.LogCaptureFixture
) -> None:
    """#3146 review: only a hit or a write was logged, so a model's cache hit rate could not
    be read; a miss logs its input too."""
    import logging

    with caplog.at_level(logging.INFO, logger="app.gateways.llm_spend"):
        llm_spend.charge_response("free-chat", _charged(_completion("{}"), 0.002), {})

    assert (
        "call_cache model=free-chat input_tokens=1000 cached_input_tokens=0 cache_write_tokens=0"
    ) in caplog.text


async def test_every_paid_call_in_a_turn_is_the_turns_once(model_spend_redis) -> None:
    """#3146 review: a scan's OCR reached the turn's cost and a web search did not. Every
    spend recorded while the turn runs is the turn's (a search, a photo lookup, a picture),
    a model call's once though it is recorded on its own task."""
    import asyncio

    from app.core.spend_counter import record_global_spend

    async def turn() -> float | None:
        turn_spend.begin_turn_spend()
        llm_spend.meter_reported_cost("mathpix", 0.004)
        await drain_background_tasks(timeout_seconds=2)  # its own task recorded it
        await record_global_spend(model_spend_redis, 0.008)  # a web search
        return turn_spend.turn_spend_usd()

    assert await asyncio.create_task(turn()) == pytest.approx(0.012)


async def test_a_turns_spend_holds_every_call_its_task_and_its_tasks_meter(
    model_spend_redis,
) -> None:
    """#3146 review: the turn's read and side readers are metered but charged to no usage of
    the turn's; the turn's spend holds them, and calls in a task the turn started."""
    import asyncio

    assert turn_spend.turn_spend_usd() is None
    llm_spend.meter_reported_cost("smart-chat", 0.001)  # outside a turn: global only

    async def turn() -> float | None:
        turn_spend.begin_turn_spend()
        llm_spend.meter_reported_cost("decider", 0.0002)
        await asyncio.create_task(asyncio.sleep(0, result=None))
        side = asyncio.create_task(_side_read())
        await side
        llm_spend.charge_response("smart-chat", _charged(_completion("ok"), 0.003), {})
        return turn_spend.turn_spend_usd()

    async def _side_read() -> None:
        llm_spend.meter_reported_cost("fallback-memory-model", 0.0007)

    assert await asyncio.create_task(turn()) == pytest.approx(0.0039)
    assert turn_spend.turn_spend_usd() is None
    assert await _metered(model_spend_redis) == usd_to_micro_usd(0.0049)


async def test_a_response_with_no_cost_charges_the_turn_its_catalog_price(
    model_spend_redis,
) -> None:
    usage: dict[str, int] = {}
    llm_spend.charge_response("memory-model", _completion("{}"), usage)

    assert usage[COST] == nano_usd(llm_spend.response_cost_usd("memory-model", _completion("{}")))
    assert await _metered(model_spend_redis) == _cost("memory-model", 1_000, 200)


async def test_a_streamed_reply_is_charged_its_reported_cost(model_spend_redis) -> None:
    """The usage chunk's cost is the attempt's bill: global spend and the user's turn."""
    usage_chunk = _delta_chunk(None, _usage(4_000, 3))
    usage_chunk.usage.cost = 0.0031
    answered = _Stream([_delta_chunk("Hello."), usage_chunk])
    usage: dict[str, int] = {}

    assert await _stream_reply([answered], usage) == "Hello."

    catalog = estimate_cost_usd("smart-chat", input_tokens=4_000, output_tokens=3)
    assert usage == {
        "input": 4_000,
        "output": 3,
        COST: nano_usd(0.0031),
        CATALOG: nano_usd(catalog or 0.0),
    }
    assert await _metered(model_spend_redis) == usd_to_micro_usd(0.0031)


async def test_a_stream_cut_before_its_usage_is_charged_the_catalog_estimate() -> None:
    answered = _Stream([_delta_chunk("Hello, world")])  # no usage chunk: 1,000 + 3 tokens
    usage: dict[str, int] = {}

    assert await _stream_reply([answered], usage) == "Hello, world"

    expected = estimate_cost_usd(
        "smart-chat", input_tokens=usage["input"], output_tokens=usage["output"]
    )
    assert usage[COST] == nano_usd(expected or 0.0)


def test_a_whole_responses_charge_goes_through_the_one_patchable_meter() -> None:
    """The need evals price a run by patching ``meter_model_call``: a structured read or a
    tool selection (``charge_response``) must reach it, never the real counter."""
    seen: list[str] = []
    with patch.object(llm_spend, "meter_model_call", lambda alias, _response: seen.append(alias)):
        llm_spend.charge_response("memory-model", _completion("{}"), {})
    assert seen == ["memory-model"]


async def test_a_turn_resumed_in_another_task_keeps_its_spend(model_spend_redis) -> None:
    """#3146 review: a Stop on live talk leaves the turn's stream parked, and
    ``finish_open_stream`` resumes it in the socket's task, where no turn's spend was set:
    the finalize it starts read none. Every step of the stream is the turn's; the resuming
    task keeps no spend after it."""
    import asyncio
    from collections.abc import AsyncIterator

    from app.modules.chat.turn_trace import traced_turn

    seen: list[float | None] = []

    @traced_turn("new")
    async def stream() -> AsyncIterator[str]:
        llm_spend.meter_reported_cost("decider", 0.0002)
        yield "first"
        llm_spend.meter_reported_cost("smart-chat", 0.003)
        seen.append(turn_spend.turn_spend_usd())
        yield "second"

    tokens = stream()

    async def start() -> str:  # the turn's own task
        return await anext(tokens)

    assert await asyncio.create_task(start()) == "first"

    async def resume() -> float | None:  # the socket's task: no turn's spend of its own
        assert await anext(tokens) == "second"
        return turn_spend.turn_spend_usd()

    after = await asyncio.create_task(resume())
    assert seen == [pytest.approx(0.0032)]
    assert after is None


async def test_work_outside_the_turn_is_never_its_cost(model_spend_redis) -> None:
    """#3146 review: a call the turn does not wait for (an answer
    photo, a picture beside the reply) counted or not by when it ended. Started with
    ``outside_turn``, it counts on the Redis spend counter only; voice never counts."""
    import asyncio

    from app.services import quota as quota_service

    async def side_call() -> None:
        llm_spend.meter_reported_cost("free-chat", 0.004)

    turn_spend.begin_turn_spend()
    await asyncio.create_task(turn_spend.outside_turn(side_call()))
    await quota_service.record_voice_spend(model_spend_redis, 0.01)
    assert turn_spend.turn_spend_usd() == 0.0


async def test_a_side_call_keeps_its_share_of_the_turns_cost_apart(model_spend_redis) -> None:
    """#3146 review: the turn's log blended a side call's charge and catalog price with the
    reply's. ``charge_response`` keeps its share apart, so the reply's own can be named."""
    from app.gateways.stream_usage import SIDE_ESTIMATED

    usage: dict[str, int] = {}
    llm_spend.charge_response("free-chat", _charged(_completion("{}"), 0.002), usage)
    llm_spend.charge_response("free-chat", _completion("{}"), usage)  # no cost reported
    assert usage[SIDE_COST] == usage[COST]
    assert usage[SIDE_CATALOG] == usage[CATALOG]
    assert usage[SIDE_ESTIMATED] == usage[ESTIMATED] == 1


async def test_calls_beside_the_reply_run_outside_its_spend(monkeypatch) -> None:
    """#3146 review: an answer photo, a picture beside the reply and caching follow-up
    questions finish after finalize may read the turn's spend: each runs outside it, so the
    turn's cost never depends on when it ended."""
    import asyncio
    from types import SimpleNamespace as NS
    from uuid import uuid4

    from app.modules.chat.related import related_prompts
    from app.modules.chat.related.model_prompts import RelatedQuestions
    from app.modules.images import answer_photo, reply_picture
    from app.modules.images import search as image_search
    from app.tests.fakes import isolated_settings

    seen: list[float | None] = []

    async def photos(*_args, **_kwargs):
        seen.append(turn_spend.turn_spend_usd())
        return []

    async def drawn(*_args, **_kwargs):
        seen.append(turn_spend.turn_spend_usd())
        return None

    async def questions(*_args, **_kwargs):
        seen.append(turn_spend.turn_spend_usd())
        return None

    monkeypatch.setattr(image_search, "photos_for_answer", photos)
    monkeypatch.setattr(reply_picture, "draw_unlinked", drawn)
    monkeypatch.setattr(related_prompts, "_related_prompts_event", questions)
    monkeypatch.setattr(related_prompts, "_read_by_the_turn", lambda *_args: False)

    turn_spend.begin_turn_spend()
    user = NS(id=uuid4(), locale="en", plan="free")
    await answer_photo.AnswerPhoto(isolated_settings(), user)._start("Eiffel Tower")  # type: ignore[arg-type]
    picture = reply_picture.ReplyPicture.start(
        isolated_settings(),
        user=user,  # type: ignore[arg-type]
        chat_id=uuid4(),
        prompt="a cat",
    )
    assert picture._task is not None
    await picture._task
    task = related_prompts.schedule_related_prompts(
        None,  # type: ignore[arg-type]
        isolated_settings(),
        message_id="m",
        question="What is a cat?",
        answer="A small animal.",
        result=RelatedQuestions(practice=False, questions=["What do cats eat?"]),
    )
    assert task is not None
    await task
    assert seen == [None, None, None]
    assert turn_spend.turn_spend_usd() == 0.0
    await asyncio.sleep(0)
