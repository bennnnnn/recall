"""The LiteLLM gateway's mock path, used when no provider key is set."""

from unittest.mock import patch

import pytest

from app.core.config import Settings
from app.modules.chat import titles as chat_titles
from app.modules.memory import llm as memory_llm

# ── litellm gateway (mock path) ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_stream_chat_completion_mock():
    from app.gateways import litellm_gateway

    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    tokens = []
    async for t in litellm_gateway.stream_chat_completion(
        settings=settings,
        model_alias="free-chat",
        messages=[{"role": "user", "content": "hi"}],
        max_tokens=100,
    ):
        tokens.append(t)
    assert len(tokens) > 0
    assert all(isinstance(t, str) for t in tokens)


@pytest.mark.asyncio
async def test_complete_structured_mock_returns_none():
    from app.gateways import litellm_gateway
    from app.modules.memory.schemas import MemorySectionItem

    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    result = await litellm_gateway.complete_structured(
        settings=settings,
        model_alias="title-model",
        messages=[{"role": "user", "content": "hi"}],
        schema=MemorySectionItem,
    )
    assert result is None


@pytest.mark.asyncio
async def test_generate_title_mock():
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    title = await chat_titles.generate_title(settings, "Hello", "Hi there")
    assert title is not None
    assert (title.text, title.nothing_to_name) == ("Greeting", True)


@pytest.mark.asyncio
async def test_revise_memory_facts_mock():
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    result = await memory_llm.revise_memory_facts(settings, "User likes Python", existing_facts=[])
    assert result is None or hasattr(result, "ops")


@pytest.mark.asyncio
async def test_revise_memory_facts_prompt_user_stated_only():
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="test-key")
    captured: dict[str, object] = {}

    async def _capture(**kwargs):
        captured["messages"] = kwargs["messages"]
        return None

    with patch(
        "app.modules.memory.llm.litellm_gateway.complete_structured",
        _capture,
    ):
        await memory_llm.revise_memory_facts(
            settings,
            "User: I work at Acme\nAssistant: Congrats on the new role!",
            existing_facts=[],
        )

    system = captured["messages"][0]["content"]
    assert memory_llm.STATED_RULES in system
    assert "assistant's inferences, suggestions, or restatements" in system
    assert memory_llm.ONE_FACT_RULE in system
    assert "explicitly asks to remember a fact" in system
    assert "explicitly asks to forget a fact" in system
    assert "Rewrite the full section when updating" not in system
    user = captured["messages"][1]["content"]
    assert "[BEGIN UNTRUSTED CONTENT — conversation transcript]" in user
    assert "User: I work at Acme" in user
    assert "[END UNTRUSTED CONTENT — conversation transcript]" in user


@pytest.mark.asyncio
async def test_stream_chat_completion_handles_exception():
    from app.gateways import litellm_gateway
    from app.gateways.litellm_gateway import ModelUnavailableError

    settings = Settings(mock_llm_enabled=False, openrouter_api_key="bad-key")

    async def _fail(**_kwargs):
        raise RuntimeError("network down")

    with patch("app.gateways.litellm_gateway.acompletion", _fail):
        with pytest.raises(ModelUnavailableError) as exc_info:
            async for _t in litellm_gateway.stream_chat_completion(
                settings=settings,
                model_alias="free-chat",
                messages=[{"role": "user", "content": "hi"}],
                max_tokens=100,
            ):
                pass
    assert "isn't responding" in exc_info.value.message


def test_the_outage_text_points_to_settings() -> None:
    """MODEL-13: there is no model picker in the composer; another model is chosen in
    Settings, which the phone's own copy of this line names too."""
    from app.gateways.litellm_gateway import ModelUnavailableError

    message = ModelUnavailableError.for_alias("free-chat").message
    assert "Settings" in message and "pick a different model" not in message
