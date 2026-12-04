"""Every OpenRouter request asks for providers that keep no data (``data_collection: deny``).

Each call site is driven with its HTTP seam faked; the last test holds any new gateway that
names OpenRouter to the same rule.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.gateways import (
    decider_gateway,
    embedding_gateway,
    image_gateway,
    litellm_gateway,
    openrouter_speech_gateway,
    provider_call,
    transcription_gateway,
)
from app.gateways.openrouter_privacy import provider_preferences
from app.models.model_catalog import CATALOG
from app.tests.fakes import isolated_settings

_DENY = {"data_collection": "deny"}
_SETTINGS = isolated_settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")


def _client(payload: Any, *, content_type: str = "application/json") -> MagicMock:
    response = MagicMock(status_code=200, headers={"content-type": content_type})
    response.json.return_value = payload
    response.content = b"ID3audio"
    response.raise_for_status.return_value = None
    client = MagicMock()
    client.post = AsyncMock(return_value=response)
    return client


def _sent(client: MagicMock) -> dict[str, Any]:
    body: dict[str, Any] = client.post.await_args.kwargs["json"]
    return body


def test_routing_options_never_turn_it_off() -> None:
    assert provider_preferences() == _DENY
    assert provider_preferences(sort="latency") == {"sort": "latency", **_DENY}
    assert provider_preferences(data_collection="allow") == _DENY


@pytest.mark.parametrize(
    "alias", [model.id for model in CATALOG if model.model.startswith("openrouter/")]
)
@pytest.mark.parametrize("latency_sensitive", [True, False])
def test_every_openrouter_completion_alias_denies_collection(
    alias: str, latency_sensitive: bool
) -> None:
    route = provider_call.resolve_route(alias)
    kwargs = provider_call.litellm_kwargs(_SETTINGS, route, latency_sensitive=latency_sensitive)
    assert kwargs["extra_body"]["provider"]["data_collection"] == "deny"


@pytest.mark.asyncio
async def test_embeddings_deny_collection(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    async def aembedding(**kwargs: Any) -> Any:
        calls.append(kwargs)
        return MagicMock(data=[{"embedding": [0.1], "index": 0}], usage=None)

    monkeypatch.setattr(embedding_gateway, "aembedding", aembedding)
    await embedding_gateway._embed_request(_SETTINGS, ["hi"])
    assert calls[0]["extra_body"] == {"provider": _DENY}


@pytest.mark.asyncio
async def test_images_deny_collection(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client({"data": []})
    monkeypatch.setattr(image_gateway, "get_pooled_client", lambda _timeout: client)
    await image_gateway.generate_via_openrouter(_SETTINGS, prompt="a cat", model="m")
    assert _sent(client)["provider"] == _DENY


@pytest.mark.asyncio
async def test_read_aloud_denies_collection(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client({}, content_type="audio/mpeg")
    monkeypatch.setattr(openrouter_speech_gateway, "get_pooled_client", lambda _timeout: client)
    await openrouter_speech_gateway.synthesize_via_openrouter(
        _SETTINGS, "Hello.", model="hexgrad/kokoro-82m", voice="af_heart"
    )
    assert _sent(client)["provider"] == {"order": ["deepinfra"], "allow_fallbacks": True, **_DENY}


@pytest.mark.asyncio
async def test_transcription_denies_collection(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client({"text": "hi"})
    monkeypatch.setattr(transcription_gateway, "get_pooled_client", lambda _timeout: client)
    await transcription_gateway.transcribe_via_openrouter(
        _SETTINGS, b"audio", filename="clip.m4a", model="openai/whisper-large-v3-turbo"
    )
    assert _sent(client)["provider"] == _DENY


@pytest.mark.asyncio
async def test_decider_denies_collection(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client({"answers": {}})
    monkeypatch.setattr(decider_gateway, "get_pooled_client", lambda _timeout: client)
    await decider_gateway.decide(_SETTINGS, model="m", state="s", questions={}, seconds=1.0)
    assert _sent(client)["provider"] == _DENY


def test_every_gateway_that_calls_openrouter_uses_the_preferences() -> None:
    """A gateway naming an OpenRouter URL or route builds its ``provider`` from the helper,
    or from ``provider_call.litellm_kwargs``, which does."""
    gateways = Path(litellm_gateway.__file__).parent
    missing = []
    for path in sorted(gateways.rglob("*.py")):
        if path.name == "openrouter_privacy.py":
            continue
        source = path.read_text()
        strings = [
            node.value
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        ]
        calls_openrouter = any("openrouter.ai/api" in text for text in strings) or any(
            text == "openrouter/" for text in strings
        )
        builds_preferences = "provider_preferences" in source or "litellm_kwargs(" in source
        if calls_openrouter and not builds_preferences:
            missing.append(path.name)
    assert missing == []
