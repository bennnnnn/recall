"""A provider's error is logged by its codes, never by the words it may repeat."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from types import ModuleType
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.gateways import (
    image_gateway,
    openai_speech_gateway,
    openrouter_speech_gateway,
    speech_gateway,
    transcription_gateway,
)
from app.gateways.provider_errors import error_codes


@pytest.mark.parametrize(
    "body, codes",
    [
        (
            {
                "error": {
                    "message": "Prompt 'my ex Sara' was flagged",
                    "type": "invalid_request_error",
                    "param": "session.audio.input",
                    "code": "moderation_blocked",
                }
            },
            "code=moderation_blocked type=invalid_request_error param=session.audio.input",
        ),
        (
            {
                "error": {
                    "code": 400,
                    "message": "no",
                    "metadata": {"provider_name": "Azure", "raw": "Sara"},
                }
            },
            "code=400 provider_name=Azure",
        ),
        (
            {"error": {"code": 400, "metadata": {"provider_name": "Google AI Studio"}}},
            "code=400 provider_name=Google AI Studio",
        ),
        ({"error": {"metadata": {"provider_name": "we refused to read this about Sara"}}}, "none"),
        ({"error": {"metadata": {"provider_name": "Sara is ill"}}}, "none"),
        ({"error": {"metadata": {"provider_name": "my ex Sara"}}}, "none"),
        # A sentence where a code belongs is no code.
        ({"error": {"code": "the prompt about Sara was refused"}}, "none"),
        ({"error": "Sara"}, "none"),
        (["Sara"], "none"),
    ],
)
def test_only_codes_are_kept(body: Any, codes: str) -> None:
    assert error_codes(httpx.Response(400, json=body)) == codes


def test_a_body_that_is_no_json_says_none() -> None:
    assert error_codes(httpx.Response(502, text="<html>Sara</html>")) == "none"


_SETTINGS = Settings(openai_api_key="k", openrouter_api_key="k")
_ASKED = "Sara is ill"
# Each call that logs a refusal: its gateway, the call, and what it answers when refused.
_CALLS: dict[str, tuple[ModuleType, Callable[[], Awaitable[object]], object]] = {
    "picture": (
        image_gateway,
        lambda: image_gateway.generate_via_openrouter(_SETTINGS, prompt=_ASKED, model="m"),
        None,
    ),
    "Kokoro speech": (
        openrouter_speech_gateway,
        lambda: openrouter_speech_gateway.synthesize_via_openrouter(
            _SETTINGS, _ASKED, model="m", voice="v"
        ),
        None,
    ),
    "OpenRouter transcription": (
        transcription_gateway,
        lambda: transcription_gateway.transcribe_via_openrouter(
            _SETTINGS, b"clip", filename="a.m4a", model="m"
        ),
        None,
    ),
    "OpenAI transcription": (
        speech_gateway,
        lambda: speech_gateway.transcribe_via_openai(
            _SETTINGS, b"clip", filename="a.m4a", model="m"
        ),
        None,
    ),
    "dictation secret": (
        openai_speech_gateway,
        lambda: openai_speech_gateway.create_transcription_client_secret(
            _SETTINGS, model="m", language=None, safety_identifier="u"
        ),
        None,
    ),
    "live call": (
        openai_speech_gateway,
        lambda: openai_speech_gateway.create_realtime_call(
            _SETTINGS, client_secret="s", offer_sdp=_ASKED
        ),
        None,
    ),
    "live hang-up": (
        openai_speech_gateway,
        lambda: openai_speech_gateway.hangup_realtime_call(_SETTINGS, "rtc_abc123"),
        "failed",
    ),
}


@pytest.mark.parametrize("name", _CALLS)
async def test_a_refused_call_is_logged_by_its_codes(
    name: str, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The provider's message quotes what was sent; only its codes reach the log."""
    module, call, failed = _CALLS[name]
    error = {"code": "refused_words", "message": f"cannot take: {_ASKED}"}
    refuse = httpx.MockTransport(lambda _request: httpx.Response(400, json={"error": error}))
    client = httpx.AsyncClient(transport=refuse)
    monkeypatch.setattr(module, "get_pooled_client", lambda *_a, **_kw: client)
    assert await call() == failed
    assert "refused_words" in caplog.text
    assert "Sara" not in caplog.text
