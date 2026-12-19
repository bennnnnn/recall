from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import Settings
from app.gateways import litellm_gateway, provider_call


def test_latency_sensitive_openrouter_kwargs_prefer_low_ttft_provider() -> None:
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    route = provider_call.resolve_route("free-chat")

    kwargs = provider_call.litellm_kwargs(settings, route, latency_sensitive=True)

    assert kwargs["extra_body"] == {"provider": {"sort": "latency", "data_collection": "deny"}}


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
    assert call.kwargs["extra_body"] == {"provider": {"sort": "latency", "data_collection": "deny"}}


def test_ordinary_question_turns_thinking_off_for_models_that_allow_it() -> None:
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")

    qwen = provider_call.litellm_kwargs(
        settings,
        provider_call.resolve_route("qwen-4"),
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
    assert qwen["extra_body"]["reasoning"] == {"enabled": False}
    assert haiku["extra_body"]["reasoning"] == {"effort": "none"}
    assert deepseek["extra_body"]["reasoning"] == {"effort": "none"}
    assert qwen["extra_body"]["provider"] == {"sort": "latency", "data_collection": "deny"}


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
    "sort": "price",
    "quantizations": ["fp8", "fp16", "bf16", "fp32"],
    "data_collection": "deny",
}


@pytest.mark.parametrize(
    "alias, stem, provider",
    [
        # DeepSeek's maths, physics or chemistry reply: its cheapest host at fp8 or better
        # (owner, 2026-12-19: "stem slow and chat fast").
        ("smart-chat", True, _CHEAPEST_FULL_PRECISION),
        # Its chat reply keeps the fastest host.
        ("smart-chat", False, {"sort": "latency", "data_collection": "deny"}),
        # A model that does not allow it keeps the fastest host on a STEM turn too.
        ("free-chat", True, {"sort": "latency", "data_collection": "deny"}),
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
    full-precision host, and its backup (Haiku, which does not allow it) for the fastest."""
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    sent: list[dict[str, object]] = []

    async def completion(**kwargs):
        sent.append(kwargs["extra_body"]["provider"])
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
    assert sent == [_CHEAPEST_FULL_PRECISION, {"sort": "latency", "data_collection": "deny"}]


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
        if provider.get("sort") == "price":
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
        (deepseek, {"sort": "latency", "data_collection": "deny"}),
    ]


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
