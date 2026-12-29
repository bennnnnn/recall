import logging
from unittest.mock import AsyncMock, MagicMock, patch

import fakeredis
import pytest

from app.core.config import Settings
from app.gateways import litellm_gateway, provider_call, stream_signals
from app.gateways.llm_spend import billed_tokens
from app.gateways.provider_call import ModelUnavailableError
from app.gateways.stream_signals import CONTENT_FILTER, FILTER_ENDED, THOUGHT_OUT, StreamAttempt
from app.gateways.stream_thinking import AttemptThinking, ThinkingPlan
from app.services.model_health import model_of


def test_latency_sensitive_openrouter_kwargs_prefer_low_ttft_provider() -> None:
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    route = provider_call.resolve_route("fallback-vision-model")

    kwargs = provider_call.litellm_kwargs(settings, route, latency_sensitive=True)

    assert kwargs["extra_body"] == {"provider": {"sort": "latency", "data_collection": "deny"}}


def test_haiku_asks_amazon_first_and_may_go_elsewhere() -> None:
    """Amharic's replies began 0.73 s in on OpenRouter's fastest host, 0.50 on Claude on AWS."""
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    route = provider_call.resolve_route("free-chat")

    kwargs = provider_call.litellm_kwargs(settings, route, latency_sensitive=True)

    assert kwargs["extra_body"] == {"provider": _AMAZON_FIRST}
    waited_for_by_nobody = provider_call.litellm_kwargs(settings, route)
    assert waited_for_by_nobody["extra_body"] == {"provider": {"data_collection": "deny"}}


_AMAZON_FIRST = {"order": ["claude-on-aws", "amazon-bedrock"], "data_collection": "deny"}
_CAPPED = {
    "sort": "latency",
    "max_price": {"prompt": 0.11, "completion": 0.45},
    "data_collection": "deny",
}


def test_a_capped_model_takes_its_fastest_host_under_the_cap() -> None:
    """The fastest host of all asked eight times the usual price (2026-12-28)."""
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    for alias in ("everyday-chat", "title-model"):
        route = provider_call.resolve_route(alias)
        assert route.host_price_cap is not None
        prompt, completion = route.host_price_cap
        # A background call too: the turn waits on the title model's quick read.
        for latency_sensitive in (True, False):
            kwargs = provider_call.litellm_kwargs(
                settings, route, latency_sensitive=latency_sensitive
            )
            assert kwargs["extra_body"]["provider"] == {
                "sort": "latency",
                "max_price": {"prompt": prompt, "completion": completion},
                "data_collection": "deny",
            }


def test_background_openrouter_kwargs_keep_default_provider_routing() -> None:
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    route = provider_call.resolve_route("memory-model")

    kwargs = provider_call.litellm_kwargs(settings, route)

    # Default routing (no sort), and still no provider that keeps the data.
    assert kwargs["extra_body"] == {"provider": {"data_collection": "deny"}}


@pytest.mark.asyncio
async def test_visible_stream_passes_latency_routing_to_litellm() -> None:
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")

    class OneChunk:
        def __init__(self) -> None:
            self.done = False

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self.done:
                raise StopAsyncIteration
            self.done = True
            delta = MagicMock()
            delta.content = "hello"
            choice = MagicMock()
            choice.delta = delta
            choice.finish_reason = None
            chunk = MagicMock()
            chunk.choices = [choice]
            chunk.usage = None
            return chunk

    completion = AsyncMock(return_value=OneChunk())
    with patch("app.gateways.provider_call.acompletion", completion):
        text = "".join(
            [
                token
                async for token in litellm_gateway._stream_chat_once(
                    settings=settings,
                    model_alias="free-chat",
                    messages=[{"role": "user", "content": "hi"}],
                    max_tokens=10,
                )
            ]
        )

    assert text == "hello"
    call = completion.await_args
    assert call is not None
    assert call.kwargs["extra_body"] == {"provider": _AMAZON_FIRST}


def test_ordinary_question_turns_thinking_off_for_models_that_allow_it() -> None:
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")

    tiebreak = provider_call.litellm_kwargs(
        settings,
        provider_call.resolve_route("tiebreak-model"),
        latency_sensitive=True,
        thinking=False,
    )
    haiku = provider_call.litellm_kwargs(
        settings,
        provider_call.resolve_route("free-chat"),
        latency_sensitive=True,
        thinking=False,
    )
    deepseek = provider_call.litellm_kwargs(
        settings,
        provider_call.resolve_route("smart-chat"),
        latency_sensitive=True,
        thinking=False,
    )
    assert tiebreak["extra_body"]["reasoning"] == {"enabled": False}
    assert haiku["extra_body"]["reasoning"] == {"effort": "none"}
    assert deepseek["extra_body"]["reasoning"] == {"effort": "none"}
    assert tiebreak["extra_body"]["provider"] == {"sort": "latency", "data_collection": "deny"}


def test_hard_job_asks_for_the_cheapest_level_that_thinks() -> None:
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")

    proving = provider_call.litellm_kwargs(
        settings,
        provider_call.resolve_route("free-chat"),
        latency_sensitive=True,
        thinking=True,
    )
    hard = provider_call.litellm_kwargs(
        settings,
        provider_call.resolve_route("smart-chat"),
        latency_sensitive=True,
        thinking=True,
    )
    unpriced = provider_call.litellm_kwargs(
        settings,
        provider_call.resolve_route("embedding-model"),
        latency_sensitive=True,
        thinking=False,
    )

    # Claude Haiku 5.5: a hard turn gets its lowest level that thinks, not "max".
    assert proving["extra_body"]["reasoning"] == {"effort": "low"}
    # DeepSeek thinks at "high" by default; a hard turn asks for "low".
    assert hard["extra_body"]["reasoning"] == {"effort": "low"}
    assert "reasoning" not in unpriced["extra_body"]


_CHEAPEST_FULL_PRECISION = {
    "order": ["pareto-inference/fp8", "ornn/fp8"],
    "quantizations": ["fp8", "fp16", "bf16", "fp32"],
    "max_price": {"prompt": 0.11, "completion": 0.45},
    "data_collection": "deny",
}


@pytest.mark.parametrize(
    "alias, stem, provider",
    [
        # DeepSeek's maths, physics or chemistry reply: its cheapest host at fp8 or better
        # (owner, 2026-12-19: "stem slow and chat fast").
        ("smart-chat", True, _CHEAPEST_FULL_PRECISION),
        ("everyday-chat", True, _CHEAPEST_FULL_PRECISION),
        # Its chat reply keeps the fastest host under its price cap.
        ("smart-chat", False, _CAPPED),
        # A model that does not allow it keeps the fastest host on a STEM turn too.
        ("free-chat", True, _AMAZON_FIRST),
    ],
)
def test_a_stem_reply_goes_to_the_cheapest_full_precision_host_where_allowed(
    alias: str, stem: bool, provider: dict[str, object]
) -> None:
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    route = provider_call.resolve_route(alias)
    kwargs = provider_call.litellm_kwargs(settings, route, latency_sensitive=True, stem=stem)
    assert kwargs["extra_body"]["provider"] == provider


@pytest.mark.asyncio
async def test_a_stem_stream_sends_its_routing_on_every_attempt() -> None:
    """Each attempt's call carries the STEM flag: DeepSeek asks for its cheapest
    full-precision host, then (down there) its usual hosts, and its backup (which does not
    allow it) the fastest."""
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    sent: list[tuple[str, dict[str, object]]] = []

    async def completion(**kwargs):
        sent.append((kwargs["model"], kwargs["extra_body"]["provider"]))
        if "deepseek" in kwargs["model"]:
            raise RuntimeError("provider down")
        return _one_chunk("ok")

    with patch("app.gateways.provider_call.acompletion", completion):
        tokens = [
            token
            async for token in litellm_gateway.stream_chat_completion(
                settings=settings,
                model_alias="smart-chat",
                messages=[{"role": "user", "content": "Solve 2x + 5 = 17"}],
                max_tokens=10,
                fallback_aliases=["free-chat"],
                stem=True,
            )
        ]
    assert tokens == ["ok"]
    deepseek, backup = (provider_call.resolve_route(a).model for a in ("smart-chat", "free-chat"))
    assert sent == [
        (deepseek, _CHEAPEST_FULL_PRECISION),
        (deepseek, _CAPPED),
        (backup, _AMAZON_FIRST),
    ]


@pytest.mark.asyncio
async def test_stem_hosts_refused_ask_the_same_model_on_its_usual_hosts() -> None:
    """None of DeepSeek's hosts left matching the filter: OpenRouter answers 404 "No
    endpoints found". The same model is asked once more, on its usual hosts, before any
    backup; a second refusal there hands on as any refused request does."""
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    sent: list[tuple[str, dict[str, object]]] = []

    class NoEndpoints(Exception):
        status_code = 404

    async def completion(**kwargs):
        provider = kwargs["extra_body"]["provider"]
        sent.append((kwargs["model"], provider))
        if "quantizations" in provider:
            raise NoEndpoints("No endpoints found matching your data policy")
        return _one_chunk("ok")

    with patch("app.gateways.provider_call.acompletion", completion):
        tokens = [
            token
            async for token in litellm_gateway.stream_chat_completion(
                settings=settings,
                model_alias="smart-chat",
                messages=[{"role": "user", "content": "Solve 2x + 5 = 17"}],
                max_tokens=10,
                fallback_aliases=["free-chat"],
                stem=True,
            )
        ]
    assert tokens == ["ok"]
    deepseek = provider_call.resolve_route("smart-chat").model
    assert sent == [
        (deepseek, _CHEAPEST_FULL_PRECISION),
        (deepseek, _CAPPED),
    ]


class _NoEndpoints(Exception):
    status_code = 404


class _ServerDown(Exception):
    status_code = 500


async def _stem_reply(completion, fallback_aliases: list[str]) -> list[str]:
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    with patch("app.gateways.provider_call.acompletion", completion):
        return [
            token
            async for token in litellm_gateway.stream_chat_completion(
                settings=settings,
                model_alias="smart-chat",
                messages=[{"role": "user", "content": "Solve 2x + 5 = 17"}],
                max_tokens=10,
                fallback_aliases=fallback_aliases,
                stem=True,
            )
        ]


@pytest.mark.asyncio
async def test_a_model_refused_on_both_host_pools_hands_on_to_the_backup() -> None:
    """Refused on its STEM hosts and again on its usual ones: the backup answers, and the
    model is never asked a third time."""
    sent: list[tuple[str, dict[str, object]]] = []
    deepseek = provider_call.resolve_route("smart-chat").model

    async def completion(**kwargs):
        sent.append((kwargs["model"], kwargs["extra_body"]["provider"]))
        if kwargs["model"] == deepseek:
            raise _NoEndpoints("No endpoints found")
        return _one_chunk("ok")

    assert await _stem_reply(completion, ["free-chat"]) == ["ok"]
    assert sent == [
        (deepseek, _CHEAPEST_FULL_PRECISION),
        (deepseek, _CAPPED),
        (
            provider_call.resolve_route("free-chat").model,
            _AMAZON_FIRST,
        ),
    ]


@pytest.mark.asyncio
async def test_a_stem_hosts_refusal_leaves_a_one_model_user_their_retry() -> None:
    """A one-model user: the STEM hosts refuse, the usual hosts fail before any text, and the
    model still gets the one retry any reply gets."""
    sent: list[dict[str, object]] = []

    async def completion(**kwargs):
        provider = kwargs["extra_body"]["provider"]
        sent.append(provider)
        if "quantizations" in provider:
            raise _NoEndpoints("No endpoints found")
        if len(sent) == 2:
            raise _ServerDown("upstream error")
        return _one_chunk("ok")

    assert await _stem_reply(completion, []) == ["ok"]
    assert sent == [_CHEAPEST_FULL_PRECISION, _CAPPED, _CAPPED]


class _RateLimited(Exception):
    status_code = 429


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [_RateLimited("busy"), _ServerDown("upstream error")])
async def test_a_stem_hosts_failure_asks_the_usual_hosts_and_leaves_the_model_healthy(
    error: Exception,
) -> None:
    """#3147 review: every cheap host answering 429 (or failing) left a one-model user an
    error, and its sample opened smart-chat's breaker for chat turns too. A failure of the
    STEM pool asks the same model on its usual hosts, and is not counted against it."""
    sent: list[dict[str, object]] = []
    attempts: list[StreamAttempt] = []

    async def completion(**kwargs):
        provider = kwargs["extra_body"]["provider"]
        sent.append(provider)
        if "quantizations" in provider:
            raise error
        return _one_chunk("ok")

    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    with patch("app.gateways.provider_call.acompletion", completion):
        tokens = [
            token
            async for token in litellm_gateway.stream_chat_completion(
                settings=settings,
                model_alias="smart-chat",
                messages=[{"role": "user", "content": "Solve 2x + 5 = 17"}],
                max_tokens=10,
                fallback_aliases=[],
                attempts=attempts,
                stem=True,
            )
        ]
    assert tokens == ["ok"]
    assert sent == [_CHEAPEST_FULL_PRECISION, _CAPPED]
    assert [(a.stem_hosts, a.failed, a.model_failed) for a in attempts] == [
        (True, True, False),
        (False, False, False),
    ]


@pytest.mark.asyncio
async def test_a_stem_attempt_that_failed_after_its_text_rests_the_hosts_not_the_model() -> None:
    """#3147 review: text already shown asks no other hosts, so the turn failed on the cheap
    hosts alone. Counted against the model, it opened DeepSeek's breaker for chat turns too,
    whose usual hosts never failed, while a success there counted nothing: a try on the cheap
    hosts tells the breaker nothing either way, and rests those hosts instead."""
    attempts: list[StreamAttempt] = []
    rests: list[str] = []

    async def rest(alias: str) -> None:
        rests.append(alias)

    class Partway:
        """One chunk of text, then the host fails."""

        def __init__(self) -> None:
            self.first = _one_chunk("Given: a = 2 m/s². ")
            self.sent = False

        def __aiter__(self):
            return self

        async def __anext__(self):
            if not self.sent:
                self.sent = True
                chunk = await self.first.__anext__()
                chunk.choices[0].finish_reason = None
                return chunk
            raise _ServerDown("upstream error")

    async def completion(**kwargs):
        return Partway()

    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    with patch("app.gateways.provider_call.acompletion", completion):
        with pytest.raises(ModelUnavailableError):
            async for _token in litellm_gateway.stream_chat_completion(
                settings=settings,
                model_alias="smart-chat",
                messages=[{"role": "user", "content": "Solve it"}],
                max_tokens=10,
                fallback_aliases=[],
                attempts=attempts,
                stem=True,
                stem_hosts_rest=rest,
            ):
                pass
    assert rests == ["smart-chat"]
    assert len(attempts) == 1
    cheap = attempts[0]
    assert (cheap.stem_hosts, cheap.failed, cheap.model_failed, cheap.stem_hosts_failed) == (
        True,
        True,
        False,
        True,
    )


@pytest.mark.parametrize("cause", [CONTENT_FILTER, FILTER_ENDED, THOUGHT_OUT])
@pytest.mark.asyncio
async def test_a_filter_or_endless_thinking_keeps_the_stem_hosts(cause: str) -> None:
    """#3147 review: a failure any host would repeat asks no usual hosts, closes no cheap
    hosts to the reply's later calls and rests none for other turns; it hands on as any
    failure does (``ANY_HOST_CAUSES``)."""
    rests: list[str] = []

    async def rest(alias: str) -> None:
        rests.append(alias)

    hosts = litellm_gateway._StemHosts(True, rest=rest)
    route = provider_call.resolve_route("smart-chat")
    aliases = ["smart-chat"]
    exc = ModelUnavailableError.for_alias("smart-chat", cause=cause)
    assert not hosts.gave_up(exc, aliases, 0, route)
    assert aliases == ["smart-chat"]
    await hosts.failed("smart-chat", cause)
    assert rests == []
    cheap = StreamAttempt("smart-chat", stem_hosts=True)
    cheap.end(failed=True, cause=cause)
    assert cheap.stem_hosts_failed is False
    assert hosts.gave_up(
        ModelUnavailableError.for_alias("smart-chat", cause="server"), aliases, 0, route
    )
    assert aliases == ["smart-chat", "smart-chat"]


@pytest.mark.asyncio
async def test_a_model_not_priced_on_the_stem_hosts_counts_its_failure() -> None:
    """#3147 review: Free's maths model on a STEM turn runs on its usual hosts, so its
    failure is its own and counts against its health (no ``stem_hosts`` mark)."""
    attempts: list[StreamAttempt] = []
    sent: list[dict[str, object]] = []

    async def completion(**kwargs):
        sent.append(kwargs["extra_body"]["provider"])
        raise _ServerDown("upstream error")

    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    assert not provider_call.resolve_route("free-chat").stem_hosts_by_price
    with patch("app.gateways.provider_call.acompletion", completion):
        with pytest.raises(ModelUnavailableError):
            async for _token in litellm_gateway.stream_chat_completion(
                settings=settings,
                model_alias="free-chat",
                messages=[{"role": "user", "content": "Solve 2x + 5 = 17"}],
                max_tokens=10,
                fallback_aliases=[],
                attempts=attempts,
                stem=True,
            ):
                pass
    assert all(provider == _AMAZON_FIRST for provider in sent)
    assert attempts and all(not a.stem_hosts and a.model_failed for a in attempts)


@pytest.mark.asyncio
async def test_a_one_model_stem_attempt_gives_way_to_its_usual_hosts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """#3147 review: a one-model user's STEM attempt was the list's last, so it got no
    first-reply cap, the last model's long open wait and thinking held to nothing: a stalled
    cheap host held the student about 30 s. It gives way like an attempt with a model after
    it: its cap, the connect wait for its stream to open, and its thinking's stall and
    ceiling; the usual hosts' attempt, now the last, waits as the last does."""
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    gives_way: list[bool] = []
    thoughts: list[AttemptThinking] = []
    real_cap = stream_signals.first_reply_cap
    real_attempt = ThinkingPlan.attempt

    def cap(*args, has_next: bool, **kwargs):
        gives_way.append(has_next)
        return real_cap(*args, has_next=has_next, **kwargs)

    def attempt(self, route, *, has_next: bool) -> AttemptThinking:
        thinking = real_attempt(self, route, has_next=has_next)
        thoughts.append(thinking)
        return thinking

    async def completion(**kwargs):
        if "quantizations" in kwargs["extra_body"]["provider"]:
            raise TimeoutError  # the stream did not open in its wait
        return _one_chunk("ok")

    with (
        patch.object(litellm_gateway, "first_reply_cap", cap),
        patch.object(ThinkingPlan, "attempt", attempt),
        patch("app.gateways.provider_call.acompletion", completion),
        caplog.at_level("WARNING", logger=litellm_gateway.logger.name),
    ):
        tokens = [
            token
            async for token in litellm_gateway.stream_chat_completion(
                settings=settings,
                model_alias="smart-chat",
                messages=[{"role": "user", "content": "Solve 2x + 5 = 17"}],
                max_tokens=10,
                fallback_aliases=[],
                thinking="hard",
                stem=True,
            )
        ]
    assert tokens == ["ok"]
    assert gives_way == [True, False]
    connect = settings.chat_stream_connect_timeout_seconds
    assert connect < settings.chat_stream_timeout_seconds
    assert f"did not open: connect {connect}s" in caplog.text  # the short open wait
    stem_try, usual_try = thoughts
    assert (stem_try.held, stem_try.stall_within) == (
        True,
        settings.chat_stream_thought_idle_seconds,
    )
    assert usual_try.stall_within is None


def _thought_out():
    """A stream that thinks to the length limit and answers nothing (``THOUGHT_OUT``)."""
    chunks = []
    for reasoning, finish in (("thinking ", None), ("", "length")):
        delta = MagicMock()
        delta.content, delta.reasoning_content, delta.tool_calls = "", reasoning, None
        choice = MagicMock()
        choice.delta, choice.finish_reason = delta, finish
        chunk = MagicMock()
        chunk.choices, chunk.usage = [choice], None
        chunks.append(chunk)

    async def stream():
        for chunk in chunks:
            yield chunk

    return stream()


@pytest.mark.asyncio
async def test_a_stem_try_after_thinking_ran_out_uses_no_second_retry() -> None:
    """#3147 review: a one-model STEM reply thought out (its one retry, without thinking),
    that retry failed on the STEM hosts and again on the usual ones. The STEM failure spends
    no retry, but the drop already did: three calls, not a fourth."""
    sent: list[tuple[dict[str, object], bool]] = []

    async def completion(**kwargs):
        provider = kwargs["extra_body"]["provider"]
        sent.append((provider, "quantizations" in provider))
        if len(sent) == 1:
            return _thought_out()
        raise _ServerDown("upstream error")

    settings = Settings(
        mock_llm_enabled=False, openrouter_api_key="sk-or-test", chat_reasoning_budget_tokens=4096
    )
    with patch("app.gateways.provider_call.acompletion", completion):
        with pytest.raises(ModelUnavailableError):
            async for _token in litellm_gateway.stream_chat_completion(
                settings=settings,
                model_alias="smart-chat",
                messages=[{"role": "user", "content": "Solve 2x + 5 = 17"}],
                max_tokens=10,
                fallback_aliases=[],
                thinking="hard",
                stem=True,
            ):
                pass
    assert [on_stem for _provider, on_stem in sent] == [True, True, False]


def _one_chunk(text: str):
    class OneChunk:
        def __init__(self) -> None:
            self.done = False

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self.done:
                raise StopAsyncIteration
            self.done = True
            delta = MagicMock()
            delta.content = text
            choice = MagicMock()
            choice.delta = delta
            choice.finish_reason = "stop"
            chunk = MagicMock()
            chunk.choices = [choice]
            chunk.usage = None
            return chunk

    return OneChunk()


class _Sorted:
    """A provider that records each request's host sort (and model; "order" for a named host) and answers "ok", or
    fails while ``failing`` names the model and the sort."""

    def __init__(self, failing: set[tuple[str, str]] | None = None) -> None:
        self.sent: list[tuple[str, str]] = []
        self.failing = failing or set()

    async def __call__(self, **kwargs):
        provider = kwargs["extra_body"]["provider"]
        sent = (kwargs["model"], provider.get("sort", "order"))
        self.sent.append(sent)
        if sent in self.failing:
            raise _ServerDown("upstream error")
        return _one_chunk("ok")


async def _stem_call(provider: _Sorted, model: str, fallbacks: list[str], **hooks) -> None:
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    with patch("app.gateways.provider_call.acompletion", provider):
        async for _token in litellm_gateway.stream_chat_completion(
            settings=settings,
            model_alias=model,
            messages=[{"role": "user", "content": "Solve 2x + 5 = 17"}],
            max_tokens=10,
            fallback_aliases=fallbacks,
            stem=True,
            **hooks,
        ):
            pass


@pytest.mark.parametrize("fallbacks", [["free-chat"], []])
@pytest.mark.asyncio
async def test_a_stem_reply_tries_a_recovering_model_on_its_usual_hosts(
    fallbacks: list[str],
) -> None:
    """#3147 review: a STEM turn that tried half-open DeepSeek answered on the cheap hosts,
    which leave no sample, so the breaker stayed half-open and every turn but the next STEM
    one passed DeepSeek over; in the last slot no probe is even claimed (``may_try`` asks only
    before a model with one after it). Its try goes to the usual hosts the breaker reads,
    probe claimed or not: the gate as the reply builds it (``stream_paths._reply_gates``)."""
    from app.modules.chat.transport.stream_health import ProbeGate, ReplyHealth, stem_hosts_gate

    deepseek = provider_call.resolve_route("smart-chat").model
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    half_open = frozenset({"smart-chat"})
    probes = ProbeGate(MagicMock(), settings, half_open)
    health = ReplyHealth()
    gate = stem_hosts_gate(fakeredis.aioredis.FakeRedis(), health, half_open)
    provider = _Sorted()
    with patch("app.services.model_health.claim_probe", AsyncMock(return_value=True)):
        await _stem_call(
            provider,
            "smart-chat",
            fallbacks,
            may_try=probes,
            stem_hosts_open=gate,
            attempts=health.attempts,
        )
    assert provider.sent == [(deepseek, "latency")]
    assert [(a.alias, a.stem_hosts) for a in health.attempts] == [("smart-chat", False)]


@pytest.mark.asyncio
async def test_a_resting_backup_skips_its_stem_hosts_whatever_model_leads() -> None:
    """#3147 review: the rest was read for the turn's first model only, so DeepSeek as a
    backup still went to its resting cheap hosts and waited out the cap there again. Each
    model priced on them is asked about; a model that is not is never asked."""
    from app.modules.chat.transport.stream_health import ReplyHealth, stem_hosts_gate

    deepseek = provider_call.resolve_route("smart-chat").model
    lead = provider_call.resolve_route("free-chat").model
    redis = fakeredis.aioredis.FakeRedis()
    await redis.set(f"stem_hosts:resting:{model_of('smart-chat')}", "1")
    gate = stem_hosts_gate(redis, ReplyHealth())
    asked: list[str] = []

    async def open_for(alias: str) -> bool:
        asked.append(alias)
        return await gate(alias)

    provider = _Sorted(failing={(lead, "order")})
    await _stem_call(provider, "free-chat", ["smart-chat"], stem_hosts_open=open_for)
    assert provider.sent == [(lead, "order"), (deepseek, "latency")]
    assert asked == ["smart-chat"]


class _Refused(Exception):
    status_code = 400


async def _rests_after(cheap: Exception, usual: Exception | None) -> tuple[list[str], list[str]]:
    """The rests a one-model STEM reply asks for, as they come, and the reply's text: its
    cheapest hosts fail with ``cheap``, then its usual hosts fail with ``usual`` or answer."""
    rests: list[str] = []
    seen_at_first_token: list[str] = []

    async def rest(alias: str) -> None:
        rests.append(alias)

    async def completion(**kwargs):
        if "quantizations" in kwargs["extra_body"]["provider"]:
            raise cheap
        if usual is not None:
            raise usual
        return _one_chunk("ok")

    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    tokens: list[str] = []
    with patch("app.gateways.provider_call.acompletion", completion):
        try:
            async for token in litellm_gateway.stream_chat_completion(
                settings=settings,
                model_alias="smart-chat",
                messages=[{"role": "user", "content": "Solve 2x + 5 = 17"}],
                max_tokens=10,
                fallback_aliases=[],
                stem=True,
                stem_hosts_rest=rest,
            ):
                if not tokens:
                    seen_at_first_token.extend(rests)
                tokens.append(token)
        except ModelUnavailableError:
            pass
    return rests, seen_at_first_token


@pytest.mark.asyncio
async def test_a_stalled_stem_pool_rests_before_the_reply_ends() -> None:
    """#3147 review: the rest was written once the whole reply had streamed from the usual
    hosts (20 to 30 s), so every STEM turn starting meanwhile waited out the cap on the stalled
    pool too. It rests the moment the pool fails, before the usual hosts' first word."""
    rests, at_first_token = await _rests_after(_ServerDown("upstream error"), None)
    assert rests == ["smart-chat"]
    assert at_first_token == ["smart-chat"]


@pytest.mark.asyncio
async def test_a_refused_request_rests_the_pool_only_when_the_usual_hosts_answer_it() -> None:
    """#3147 review: a 400 or 413 the request itself caused on the cheap hosts rested the pool
    for every user's STEM turns for 3 minutes. A refusal rests it only when the model's usual
    hosts then answer the same request (a 404 "No endpoints found" from the price filter);
    when they refuse it too, the request was at fault and nothing rests."""
    rests, at_first_token = await _rests_after(_Refused("no endpoints"), None)
    assert rests == at_first_token == ["smart-chat"]  # at the usual hosts' first word
    rests, _ = await _rests_after(_Refused("prompt too large"), _Refused("prompt too large"))
    assert rests == []


def _withheld():
    """A stream the provider's content filter ends before any text: no error, no content,
    finish_reason ``content_filter``."""
    choice = MagicMock()
    choice.delta.content, choice.delta.reasoning_content, choice.delta.tool_calls = "", "", None
    choice.finish_reason = "content_filter"
    chunk = MagicMock()
    chunk.choices, chunk.usage = [choice], None

    async def stream():
        yield chunk

    return stream()


@pytest.mark.asyncio
async def test_a_reply_the_filter_withheld_with_no_error_rests_no_stem_hosts() -> None:
    """#3147 review: a provider that ended an empty stream at its content filter raised
    "empty", so the reply was asked again on the usual hosts (a second paid call the filter
    refuses too) and the cheap pool rested for every user. It is the filter's withholding
    (``FILTER_ENDED``), as a filter's error is."""
    sent: list[bool] = []
    rests: list[str] = []

    async def rest(alias: str) -> None:
        rests.append(alias)

    async def completion(**kwargs):
        sent.append("quantizations" in kwargs["extra_body"]["provider"])
        return _withheld()

    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    with patch("app.gateways.provider_call.acompletion", completion):
        with pytest.raises(ModelUnavailableError) as failed:
            async for _token in litellm_gateway.stream_chat_completion(
                settings=settings,
                model_alias="smart-chat",
                messages=[{"role": "user", "content": "Solve 2x + 5 = 17"}],
                max_tokens=10,
                fallback_aliases=[],
                stem=True,
                stem_hosts_rest=rest,
            ):
                pass
    assert failed.value.cause == FILTER_ENDED
    assert sent == [True]
    assert rests == []


@pytest.mark.asyncio
async def test_an_empty_stream_the_filter_ended_is_billed_and_leaves_no_breaker_sample(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """#3147 review: on any model, an empty stream ended at the content filter took
    ``CONTENT_FILTER``, a refusal's cause, so it went unbilled though the provider ran its
    prompt. It is withheld (no breaker sample, no second call), and billed at the prompt's
    estimate; a filter's refusal (its error, nothing run) stays unbilled."""
    attempts: list[StreamAttempt] = []
    calls: list[str] = []

    async def completion(**kwargs):
        calls.append(kwargs["model"])
        return _withheld()

    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    caplog.set_level(logging.WARNING)
    with patch("app.gateways.provider_call.acompletion", completion):
        with pytest.raises(ModelUnavailableError):
            async for _token in litellm_gateway.stream_chat_completion(
                settings=settings,
                model_alias="free-chat",
                messages=[{"role": "user", "content": "Tell me a story"}],
                max_tokens=10,
                fallback_aliases=[],
                attempts=attempts,
            ):
                pass
    assert len(calls) == 1
    [attempt] = attempts
    assert (attempt.cause, attempt.stem_hosts, attempt.model_failed) == (FILTER_ENDED, False, False)
    assert billed_tokens({}, 4000, attempt.cause) == (1000, 0)
    assert billed_tokens({}, 4000, CONTENT_FILTER) is None
    # The logs count it as a filter, as they count a filter's error (``log_filtered``).
    assert "provider_content_filter alias=free-chat call=stream" in caplog.text
