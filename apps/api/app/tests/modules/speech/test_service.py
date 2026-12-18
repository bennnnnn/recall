"""Tests for app.modules.speech.service."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import Settings
from app.gateways.speech_gateway import audio_format_from_filename
from app.modules.speech.service import (
    SPEECH_MAX_AUDIO_BYTES,
    synthesize_speech,
    transcribe_audio,
)


@pytest.mark.asyncio
async def test_transcribe_returns_mock_when_mock_llm_enabled():
    settings = Settings(
        mock_llm_enabled=True,
        openai_api_key="",
        speech_transcription_enabled=True,
    )
    with patch("app.modules.speech.service.mock_llm.should_mock_llm", return_value=True):
        text = await transcribe_audio(settings, b"fake-audio")
    assert text == "This is a mock transcription."


@pytest.mark.asyncio
async def test_transcribe_disabled_returns_none():
    settings = Settings(speech_transcription_enabled=False)
    assert await transcribe_audio(settings, b"fake-audio") is None


@pytest.mark.asyncio
async def test_transcribe_empty_payload_returns_none():
    settings = Settings(mock_llm_enabled=True, speech_transcription_enabled=True)
    assert await transcribe_audio(settings, b"") is None


@pytest.mark.asyncio
async def test_transcribe_rejects_over_shared_byte_cap():
    settings = Settings(mock_llm_enabled=True, speech_transcription_enabled=True)
    assert await transcribe_audio(settings, b"x" * (SPEECH_MAX_AUDIO_BYTES + 1)) is None


def test_audio_format_from_filename_from_filename():
    assert audio_format_from_filename("speech.m4a") == "m4a"
    assert audio_format_from_filename("clip.wav") == "wav"
    assert audio_format_from_filename("clip.mp4") == "m4a"


@pytest.mark.asyncio
async def test_transcribe_openai_multipart_api():
    settings = Settings(
        mock_llm_enabled=False,
        openai_api_key="sk-test",
        speech_transcription_enabled=True,
        speech_transcription_model="openai/gpt-4o-mini-transcribe",
    )
    response = MagicMock()
    response.status_code = 200
    response.raise_for_status = MagicMock()
    response.json.return_value = {"text": "hello there"}

    client = AsyncMock()
    client.post = AsyncMock(return_value=response)
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=None)

    with patch("app.gateways.speech_gateway.get_pooled_client", return_value=client):
        text = await transcribe_audio(settings, b"audio-bytes", filename="speech.m4a")

    assert text == "hello there"
    call = client.post.call_args
    assert call.args[0] == "https://api.openai.com/v1/audio/transcriptions"
    body = call.kwargs["data"]
    assert body["model"] == "gpt-4o-mini-transcribe"
    assert call.kwargs["files"] == {"file": ("speech.m4a", b"audio-bytes")}
    assert call.kwargs["headers"] == {"Authorization": "Bearer sk-test"}
    assert "language" not in body


@pytest.mark.asyncio
async def test_transcribe_openai_sends_language_hint():
    settings = Settings(
        mock_llm_enabled=False,
        openai_api_key="sk-test",
        speech_transcription_enabled=True,
        speech_transcription_model="openai/gpt-transcribe",
    )
    response = MagicMock()
    response.status_code = 200
    response.raise_for_status = MagicMock()
    response.json.return_value = {"text": "hello there"}

    client = AsyncMock()
    client.post = AsyncMock(return_value=response)

    with patch("app.gateways.speech_gateway.get_pooled_client", return_value=client):
        text = await transcribe_audio(
            settings,
            b"audio-bytes",
            filename="speech.m4a",
            language="en-US",
        )

    assert text == "hello there"
    body = client.post.call_args.kwargs["data"]
    assert body["model"] == "gpt-4o-mini-transcribe"
    assert body["language"] == "en"


@pytest.mark.asyncio
async def test_transcribe_drops_watching_hallucination_on_tiny_clip():
    settings = Settings(
        mock_llm_enabled=False,
        openai_api_key="sk-test",
        speech_transcription_enabled=True,
        speech_transcription_model="openai/gpt-transcribe",
    )
    response = MagicMock()
    response.status_code = 200
    response.raise_for_status = MagicMock()
    response.json.return_value = {"text": "Thank you for watching!"}

    client = AsyncMock()
    client.post = AsyncMock(return_value=response)

    with patch("app.gateways.speech_gateway.get_pooled_client", return_value=client):
        text = await transcribe_audio(settings, b"tiny", filename="speech.m4a")

    assert text == ""


@pytest.mark.asyncio
async def test_transcribe_openai_empty_text_is_success():
    """Silence is a valid STT result — not a provider failure."""
    settings = Settings(
        mock_llm_enabled=False,
        openai_api_key="sk-test",
        speech_transcription_enabled=True,
        speech_transcription_model="openai/gpt-transcribe",
    )
    response = MagicMock()
    response.status_code = 200
    response.raise_for_status = MagicMock()
    response.json.return_value = {"text": ""}

    client = AsyncMock()
    client.post = AsyncMock(return_value=response)

    with patch("app.gateways.speech_gateway.get_pooled_client", return_value=client):
        text = await transcribe_audio(settings, b"silence-m4a", filename="speech.m4a")

    assert text == ""


@pytest.mark.asyncio
async def test_transcribe_openai_http_error_is_none():
    settings = Settings(
        mock_llm_enabled=False,
        openai_api_key="sk-test",
        speech_transcription_enabled=True,
    )
    response = MagicMock()
    response.status_code = 502
    response.text = "upstream down"
    response.raise_for_status.side_effect = Exception("502")

    client = AsyncMock()
    client.post = AsyncMock(return_value=response)

    with patch("app.gateways.speech_gateway.get_pooled_client", return_value=client):
        text = await transcribe_audio(settings, b"audio-bytes", filename="speech.m4a")

    assert text is None


@pytest.mark.asyncio
async def test_synthesize_returns_mock_when_mock_llm_enabled():
    settings = Settings(
        mock_llm_enabled=True,
        openai_api_key="",
        speech_tts_enabled=True,
    )
    with patch("app.modules.speech.service.mock_llm.should_mock_llm", return_value=True):
        result = await synthesize_speech(settings, "Hello world")
    assert result is not None
    audio, content_type = result
    assert content_type == "audio/mpeg"
    assert len(audio) > 0


@pytest.mark.asyncio
async def test_synthesize_disabled_returns_none():
    settings = Settings(speech_tts_enabled=False)
    assert await synthesize_speech(settings, "Hello") is None


@pytest.mark.asyncio
async def test_synthesize_empty_returns_none():
    settings = Settings(mock_llm_enabled=True, speech_tts_enabled=True)
    with patch("app.modules.speech.service.mock_llm.should_mock_llm", return_value=True):
        assert await synthesize_speech(settings, "   ") is None


@pytest.mark.asyncio
async def test_synthesize_uses_gemini_when_mock_llm_but_key_present():
    """Mock chat never fakes a voice whose key is set: a stub clip fails playback."""
    settings = Settings(
        mock_llm_enabled=True, openrouter_api_key="or-test", speech_tts_enabled=True
    )
    gemini = AsyncMock(return_value=(b"RIFFreal", "audio/wav"))
    with (
        patch("app.modules.speech.service.mock_llm.should_mock_llm", return_value=True),
        patch("app.modules.speech.service.gemini_speech_gateway.synthesize_via_gemini", gemini),
    ):
        result = await synthesize_speech(settings, "Привет, как дела у тебя сегодня?")

    assert result == (b"RIFFreal", "audio/wav")
    assert gemini.await_count == 1


@pytest.mark.asyncio
async def test_voice_never_uses_another_providers_key():
    # The OpenRouter key never stands in for OpenAI's transcription, nor OpenAI's for the
    # voices OpenRouter reads.
    settings = Settings(mock_llm_enabled=False, openai_api_key="", openrouter_api_key="router")
    with (
        patch("app.modules.speech.service.mock_llm.should_mock_llm", return_value=False),
        patch("app.gateways.speech_gateway.get_pooled_client") as client,
    ):
        assert await transcribe_audio(settings, b"audio") is None
        client.assert_not_called()
    voices = Settings(mock_llm_enabled=False, openai_api_key="sk-openai", openrouter_api_key="")
    with (
        patch("app.modules.speech.service.mock_llm.should_mock_llm", return_value=False),
        patch("app.modules.speech.service.gemini_speech_gateway.synthesize_via_gemini") as gemini,
    ):
        assert await synthesize_speech(voices, "Hello") is None
        gemini.assert_not_called()
