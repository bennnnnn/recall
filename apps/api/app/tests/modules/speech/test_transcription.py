"""The recorded clip's transcript, routed by the app's language.

Whisper Large V3 Turbo on OpenRouter takes English, Spanish, French, Portuguese, Russian
and Turkish; gpt-4o-transcribe on OpenAI takes Amharic; gpt-4o-mini-transcribe takes
Hindi, any other language, a clip with no language, and any clip the routes before it
failed (``speech.service.STT_ROUTES``). The app's language only picks the route: the
transcript is in the language spoken, so Whisper is never told a language (told the app's,
it translated a clip in another one) and OpenAI only gets it as a hint. Live dictation has
its own tests (``test_dictation_gateway.py``).
"""

from __future__ import annotations

import asyncio
import base64
import dataclasses
import time
from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import Settings
from app.gateways import speech_gateway, transcription_gateway
from app.modules.speech import service as speech_service
from app.modules.speech.schemas import SPEECH_MAX_AUDIO_BYTES
from app.modules.speech.service import resolve_stt_model, stt_routes_for, transcribe_audio
from app.services.quota import spend

_WHISPER_CLIENT = "app.gateways.transcription_gateway.get_pooled_client"
_OPENAI_CLIENT = "app.gateways.speech_gateway.get_pooled_client"
_WHISPER_URL = "https://openrouter.ai/api/v1/audio/transcriptions"
_OPENAI_URL = "https://api.openai.com/v1/audio/transcriptions"


def _settings(**overrides: object) -> Settings:
    return Settings.model_validate(
        {
            "mock_llm_enabled": False,
            "openrouter_api_key": "or-test",
            "openai_api_key": "sk-test",
            "speech_transcription_enabled": True,
            **overrides,
        }
    )


@pytest.fixture(autouse=True)
def _forget_refused_languages() -> Iterator[None]:
    yield
    speech_gateway._REFUSED_LANGUAGES.clear()


def _response(status_code: int, body: dict | None = None, text: str = "") -> MagicMock:
    response = MagicMock()
    response.status_code = status_code
    response.text = text or str(body or {})
    response.json.return_value = body or {}
    response.raise_for_status = MagicMock(
        side_effect=RuntimeError(f"HTTP {status_code}") if status_code >= 400 else None
    )
    return response


def _clip(rate: float) -> float:
    """A test clip's estimate: ``b"audio-bytes"`` is the smallest share of its route's rate."""
    return rate * speech_service._SMALLEST_CLIP_SHARE


def _client(*responses: MagicMock) -> MagicMock:
    client = MagicMock()
    client.post = AsyncMock(side_effect=list(responses))
    return client


@pytest.mark.parametrize(
    "language, aliases",
    [
        ("en-US", ["speech-stt-model", "speech-stt-openai-model"]),
        ("es", ["speech-stt-model", "speech-stt-openai-model"]),
        ("fr-FR", ["speech-stt-model", "speech-stt-openai-model"]),
        ("pt_BR", ["speech-stt-model", "speech-stt-openai-model"]),
        ("ru", ["speech-stt-model", "speech-stt-openai-model"]),
        ("tr", ["speech-stt-model", "speech-stt-openai-model"]),
        (
            "am",
            ["speech-stt-gemini-model", "speech-stt-openai-large-model", "speech-stt-openai-model"],
        ),
        (
            "am-ET",
            ["speech-stt-gemini-model", "speech-stt-openai-large-model", "speech-stt-openai-model"],
        ),
        ("hi-IN", ["speech-stt-openai-model"]),
        ("de", ["speech-stt-openai-model"]),
        (None, ["speech-stt-openai-model"]),
        ("", ["speech-stt-openai-model"]),
    ],
)
def test_a_clip_is_offered_to_the_transcribers_of_its_language(language, aliases):
    assert [route.alias for route in stt_routes_for(language)] == aliases


@pytest.mark.asyncio
async def test_a_whisper_language_posts_base64_json_to_openrouter_and_names_no_language():
    whisper = _client(_response(200, {"text": "hello there", "usage": {"seconds": 1.2}}))
    openai = _client()
    spent: list[float] = []

    with patch(_WHISPER_CLIENT, return_value=whisper), patch(_OPENAI_CLIENT, return_value=openai):
        text = await transcribe_audio(
            _settings(),
            b"audio-bytes",
            filename="speech.m4a",
            language="en-US",
            on_spend=spent.append,
        )

    assert text == "hello there"
    call = whisper.post.call_args
    assert call.args[0] == _WHISPER_URL
    assert call.kwargs["headers"]["Authorization"] == "Bearer or-test"
    body = call.kwargs["json"]
    assert body["model"] == "openai/whisper-large-v3-turbo"
    # Whisper writes the language it is told: a Spanish clip in an English app came back
    # in English. Told nothing, it writes what was spoken.
    assert "language" not in body and "prompt" not in body
    assert body["input_audio"] == {
        "data": base64.b64encode(b"audio-bytes").decode("ascii"),
        "format": "m4a",
    }
    openai.post.assert_not_awaited()
    assert spent == [_clip(spend.STT_WHISPER_SPEND_USD)]


@pytest.mark.asyncio
@pytest.mark.parametrize("language, code", [("hi-IN", "hi"), (None, None)])
async def test_hindi_or_no_language_goes_to_openai(language, code):
    whisper = _client()
    openai = _client(_response(200, {"text": "नमस्ते"}))
    spent: list[float] = []

    with patch(_WHISPER_CLIENT, return_value=whisper), patch(_OPENAI_CLIENT, return_value=openai):
        text = await transcribe_audio(
            _settings(), b"audio-bytes", language=language, on_spend=spent.append
        )

    assert text == "नमस्ते"
    whisper.post.assert_not_awaited()
    call = openai.post.call_args
    assert call.args[0] == _OPENAI_URL
    assert call.kwargs["data"]["model"] == "gpt-4o-mini-transcribe"
    assert call.kwargs["data"].get("language") == code
    assert spent == [_clip(spend.STT_OPENAI_SPEND_USD)]


@pytest.mark.asyncio
async def test_amharic_goes_to_gpt_4o_transcribe_and_its_refused_code_is_sent_as_nothing():
    """A prompt naming Amharic wrote spoken English in Amharic; told nothing, gpt-4o-transcribe
    wrote Amharic in Ethiopic itself."""
    openai = _client(
        _response(400, text="Language code 'am' is not recognized: param language"),
        _response(200, {"text": "ሰላም"}),
    )
    spent: list[float] = []

    gemini = _client(_response(502, text="down"))
    with patch(_WHISPER_CLIENT, return_value=gemini), patch(_OPENAI_CLIENT, return_value=openai):
        text = await transcribe_audio(
            _settings(), b"audio-bytes", language="am-ET", on_spend=spent.append
        )

    assert text == "ሰላም"
    first, second = (call.kwargs["data"] for call in openai.post.call_args_list)
    assert first["model"] == second["model"] == "gpt-4o-transcribe"
    assert first["language"] == "am"
    assert "language" not in second and "prompt" not in second
    assert spent == [_clip(spend.STT_GEMINI_SPEND_USD), _clip(spend.STT_OPENAI_LARGE_SPEND_USD)]


@pytest.mark.asyncio
async def test_a_code_openai_refused_before_is_sent_as_nothing_and_never_as_a_prompt():
    speech_gateway.mark_stt_language_refused("am")
    openai = _client(_response(200, {"text": "Yes, please."}))

    with patch(_WHISPER_CLIENT, return_value=_client()), patch(_OPENAI_CLIENT, return_value=openai):
        text = await transcribe_audio(_settings(), b"audio-bytes", language="am")

    assert text == "Yes, please."
    sent = openai.post.call_args.kwargs["data"]
    assert openai.post.await_count == 1
    assert "language" not in sent and "prompt" not in sent


@pytest.mark.asyncio
async def test_a_gpt_4o_transcribe_failure_is_asked_of_mini():
    openai = _client(_response(500, text="down"), _response(200, {"text": "ሰላም"}))
    gemini = _client(_response(502, text="down"))
    spent: list[float] = []

    with patch(_WHISPER_CLIENT, return_value=gemini), patch(_OPENAI_CLIENT, return_value=openai):
        text = await transcribe_audio(
            _settings(), b"audio-bytes", language="am", on_spend=spent.append
        )

    assert text == "ሰላም"
    models = [call.kwargs["data"]["model"] for call in openai.post.call_args_list]
    assert models == ["gpt-4o-transcribe", "gpt-4o-mini-transcribe"]
    assert spent == [
        _clip(spend.STT_GEMINI_SPEND_USD),
        _clip(spend.STT_OPENAI_LARGE_SPEND_USD),
        _clip(spend.STT_OPENAI_SPEND_USD),
    ]


@pytest.mark.asyncio
async def test_a_whisper_failure_is_asked_of_openai_and_both_are_spent():
    whisper = _client(_response(502, text="upstream down"))
    openai = _client(_response(200, {"text": "hola"}))
    calls: list[str] = []
    spent: list[float] = []

    with patch(_WHISPER_CLIENT, return_value=whisper), patch(_OPENAI_CLIENT, return_value=openai):
        text = await transcribe_audio(
            _settings(),
            b"audio-bytes",
            language="es",
            on_call=lambda: calls.append("on_call"),
            on_spend=spent.append,
        )

    assert text == "hola"
    assert whisper.post.await_count == 1 and openai.post.await_count == 1
    assert openai.post.call_args.kwargs["data"]["language"] == "es"
    assert calls == ["on_call"]  # once, before the first provider
    assert spent == [_clip(spend.STT_WHISPER_SPEND_USD), _clip(spend.STT_OPENAI_SPEND_USD)]


@pytest.mark.asyncio
async def test_whisper_silence_is_an_answer_not_a_failure():
    openai = _client()

    with (
        patch(_WHISPER_CLIENT, return_value=_client(_response(200, {"text": ""}))),
        patch(_OPENAI_CLIENT, return_value=openai),
    ):
        text = await transcribe_audio(_settings(), b"silence-m4a", language="en")

    assert text == ""
    openai.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_both_failing_is_none():
    with (
        patch(_WHISPER_CLIENT, return_value=_client(_response(502, text="down"))),
        patch(_OPENAI_CLIENT, return_value=_client(_response(500, text="down"))),
    ):
        assert await transcribe_audio(_settings(), b"audio-bytes", language="en") is None


@pytest.mark.asyncio
async def test_without_an_openrouter_key_a_whisper_language_goes_to_openai():
    whisper = _client()
    openai = _client(_response(200, {"text": "hello"}))

    with patch(_WHISPER_CLIENT, return_value=whisper), patch(_OPENAI_CLIENT, return_value=openai):
        text = await transcribe_audio(_settings(openrouter_api_key=""), b"audio", language="en")

    assert text == "hello"
    whisper.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_without_an_openai_key_hindi_asks_nobody():
    whisper, openai = _client(), _client()
    calls: list[str] = []

    with patch(_WHISPER_CLIENT, return_value=whisper), patch(_OPENAI_CLIENT, return_value=openai):
        text = await transcribe_audio(
            _settings(openai_api_key=""), b"audio", language="hi", on_call=lambda: calls.append("x")
        )

    assert text is None
    assert calls == []
    whisper.post.assert_not_awaited()
    openai.post.assert_not_awaited()


@pytest.mark.parametrize(
    "override, alias, model",
    [
        ("", "speech-stt-model", "openai/whisper-large-v3-turbo"),
        ("openai/whisper-large-v3", "speech-stt-model", "openai/whisper-large-v3"),
        ("openai/whisper-1", "speech-stt-model", "openai/whisper-1"),
        # The values of old (OpenAI-direct names, the old .env.example's suggestion) and
        # any other model are not OpenRouter Whispers: the catalog's model is used.
        ("gpt-4o-mini-transcribe", "speech-stt-model", "openai/whisper-large-v3-turbo"),
        ("openai/gpt-4o-mini-transcribe", "speech-stt-model", "openai/whisper-large-v3-turbo"),
        ("google/gemini-3.5-transcribe", "speech-stt-model", "openai/whisper-large-v3-turbo"),
        # The override is Whisper's; OpenAI's route keeps its catalog model.
        ("openai/whisper-large-v3", "speech-stt-openai-model", "openai/gpt-4o-mini-transcribe"),
    ],
)
def test_the_override_is_whispers_and_only_an_openrouter_whisper(override, alias, model):
    assert resolve_stt_model(_settings(speech_transcription_model=override), alias) == model


def _short_deadline(deadline: float, try_seconds: float) -> object:
    """The route loop with a ``deadline`` and every capped try held to ``try_seconds``."""
    routes = tuple(
        dataclasses.replace(route, try_seconds=try_seconds) if route.try_seconds else route
        for route in speech_service.STT_ROUTES
    )
    return patch.multiple(speech_service, STT_ROUTES=routes, STT_DEADLINE_SECONDS=deadline)


async def _hang(*_args: object, **_kwargs: object) -> str | None:
    await asyncio.sleep(60)
    return "never"


@pytest.mark.wall_clock
@pytest.mark.asyncio
async def test_a_hanging_whisper_host_still_leaves_openai_time():
    openai = AsyncMock(return_value="hello")
    spent: list[float] = []

    with (
        _short_deadline(deadline=1.0, try_seconds=0.05),
        patch.object(transcription_gateway, "transcribe_via_openrouter", _hang),
        patch.object(speech_gateway, "transcribe_via_openai", openai),
    ):
        started = time.monotonic()
        text = await transcribe_audio(_settings(), b"audio", language="en", on_spend=spent.append)

    assert text == "hello"
    assert time.monotonic() - started < 0.5
    assert spent == [_clip(spend.STT_WHISPER_SPEND_USD), _clip(spend.STT_OPENAI_SPEND_USD)]


@pytest.mark.wall_clock
@pytest.mark.asyncio
async def test_every_try_ends_by_the_shared_deadline():
    with (
        _short_deadline(deadline=0.2, try_seconds=0.15),
        patch.object(transcription_gateway, "transcribe_via_openrouter", _hang),
        patch.object(speech_gateway, "transcribe_via_openai", _hang),
    ):
        started = time.monotonic()
        text = await transcribe_audio(_settings(), b"audio", language="en")

    assert text is None
    assert time.monotonic() - started < 0.4


def test_the_real_tries_fit_under_the_phones_wait():
    """The phone stops waiting at 25 s; each route's cap leaves the fallback some time."""
    assert speech_service.STT_DEADLINE_SECONDS < 25
    for route in speech_service.STT_ROUTES:
        if route.try_seconds is not None:
            assert route.try_seconds <= speech_service.STT_DEADLINE_SECONDS - 5


def _post_clip(language: str) -> tuple[int, AsyncMock]:
    import fakeredis.aioredis
    from fastapi.testclient import TestClient

    from app.core.deps import get_settings_dep
    from app.tests.api_support import api_user, app_with_user

    app = app_with_user(api_user(plan="pro"))
    app.dependency_overrides[get_settings_dep] = lambda: _settings()
    record = AsyncMock()
    with (
        patch(
            "app.modules.speech.api.get_redis_client",
            return_value=fakeredis.aioredis.FakeRedis(decode_responses=True),
        ),
        patch("app.modules.speech.api.quota_service.record_voice_spend", record),
    ):
        response = TestClient(app).post(
            "/speech/transcribe",
            headers={"Authorization": "Bearer tok"},
            json={"audio_base64": base64.b64encode(b"audio").decode(), "language": language},
        )
    return response.status_code, record


def test_the_endpoint_records_both_estimates_when_both_fail():
    with (
        patch.object(
            transcription_gateway, "transcribe_via_openrouter", AsyncMock(return_value=None)
        ),
        patch.object(speech_gateway, "transcribe_via_openai", AsyncMock(return_value=None)),
    ):
        status, record = _post_clip("es")

    assert status == 502
    record.assert_awaited_once()
    assert record.await_args.args[1] == pytest.approx(
        _clip(spend.STT_WHISPER_SPEND_USD) + _clip(spend.STT_OPENAI_SPEND_USD)
    )


def test_the_endpoint_records_only_the_route_that_answered():
    with (
        patch.object(
            transcription_gateway, "transcribe_via_openrouter", AsyncMock(return_value="hola")
        ),
        patch.object(speech_gateway, "transcribe_via_openai", AsyncMock(return_value="x")),
    ):
        status, record = _post_clip("es")

    assert status == 200
    assert record.await_args.args[1] == pytest.approx(_clip(spend.STT_WHISPER_SPEND_USD))


@pytest.mark.asyncio
async def test_a_code_live_dictation_saw_refused_still_goes_to_whisper():
    """The refused-language memory is OpenAI's; it never moves a clip off Whisper's route."""
    speech_gateway.mark_stt_language_refused("es")
    whisper = _client(_response(200, {"text": "hola"}))

    with (
        patch(_WHISPER_CLIENT, return_value=whisper),
        patch(_OPENAI_CLIENT, return_value=_client()),
    ):
        text = await transcribe_audio(_settings(), b"audio", language="es")

    assert text == "hola"
    body = whisper.post.call_args.kwargs["json"]
    assert "language" not in body and "prompt" not in body


@pytest.mark.parametrize(
    "model, takes",
    [
        ("openai/whisper-large-v3-turbo", True),
        ("openai/whisper-large-v3", True),
        ("openai/whisper-1", True),
        ("openai/gpt-4o-mini-transcribe", False),
        ("gpt-4o-mini-transcribe", False),
        ("google/gemini-3.5-transcribe", False),
        ("", False),
    ],
)
def test_the_gateway_names_the_whisper_models_it_sends(model: str, takes: bool):
    assert transcription_gateway.can_transcribe_with(model) is takes


@pytest.mark.asyncio
async def test_a_400_is_a_failure_asked_once():
    """A 400 is not retried here: the route loop asks OpenAI next."""
    client = _client(_response(400, text='{"error": {"message": "Unsupported language"}}'))

    with patch(_WHISPER_CLIENT, return_value=client):
        text = await transcription_gateway.transcribe_via_openrouter(
            _settings(), b"audio", filename="a.m4a", model="m/x"
        )

    assert text is None
    assert client.post.await_count == 1


def test_every_route_names_a_catalog_alias_and_the_last_takes_any_language():
    for route in speech_service.STT_ROUTES:
        assert speech_service.model_catalog.get(route.alias)
    assert speech_service.STT_ROUTES[-1].languages is None


@pytest.mark.asyncio
async def test_amharic_is_read_by_gemini_through_openrouter_told_so():
    """Left to find the language it wrote short Amharic as Arabic or Romanian (2026-12-29)."""
    gemini = _client(_response(200, {"text": "ሰላም አዲስ አበባ", "usage": {"seconds": 2.0}}))
    openai = _client()
    spent: list[float] = []

    with patch(_WHISPER_CLIENT, return_value=gemini), patch(_OPENAI_CLIENT, return_value=openai):
        text = await transcribe_audio(
            _settings(), b"audio-bytes", language="am", on_spend=spent.append
        )

    assert text == "ሰላም አዲስ አበባ"
    body = gemini.post.call_args.kwargs["json"]
    assert body["model"] == "google/gemini-3.5-transcribe"
    assert body["language"] == "am"
    openai.post.assert_not_called()
    assert spent == [_clip(spend.STT_GEMINI_SPEND_USD)]


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["hi", None])
async def test_gemini_is_told_no_other_language(language):
    """Told "am", Hindi and Arabic came back in Ethiopic letters (2026-12-29)."""
    gemini = _client(_response(200, {"text": "आज आप कैसे हैं?"}))

    with patch(_WHISPER_CLIENT, return_value=gemini):
        await transcribe_audio(
            _settings(),
            b"audio-bytes",
            language=language,
            routes=speech_service.live_talk_routes(language),
        )

    body = gemini.post.call_args.kwargs["json"]
    assert body["model"] == "google/gemini-3.5-transcribe"
    assert "language" not in body


@pytest.mark.parametrize("language", ["am", "hi", None])
def test_a_live_talk_utterance_goes_to_gemini_first_then_its_languages_routes(language):
    """Whisper writes Amharic in Latin letters and misspells Hindi (2026-12-18)."""
    routes = [route.alias for route in speech_service.live_talk_routes(language)]
    assert routes[0] == "speech-stt-gemini-model"
    assert routes[1:] == [
        r.alias for r in stt_routes_for(language) if r.alias != "speech-stt-gemini-model"
    ]


@pytest.mark.parametrize("language", ["en", "es", "fr", "pt", "ru", "tr"])
def test_a_live_talk_utterance_in_whispers_languages_goes_to_whisper_then_gemini(language):
    """Whisper reads these right, fastest and cheapest; Gemini is its backup (owner, 2026-12-18)."""
    routes = [route.alias for route in speech_service.live_talk_routes(language)]
    assert routes == [
        "speech-stt-model",
        "speech-stt-gemini-model",
        *(r.alias for r in stt_routes_for(language)[1:]),
    ]


@pytest.mark.parametrize(
    ("size", "share"),
    [
        (40_000, 0.02),
        (1_000_000, 1_000_000 / SPEECH_MAX_AUDIO_BYTES),
        (SPEECH_MAX_AUDIO_BYTES, 1.0),
    ],
)
def test_a_clips_spend_follows_its_size(size: int, share: float) -> None:
    """A 2 s live talk turn counted the largest upload's estimate (S23, 2026-12-18)."""
    route = speech_service.live_talk_routes("en")[0]
    assert speech_service.clip_spend(route, size) == pytest.approx(route.spend_usd * share)


@pytest.mark.asyncio
async def test_a_raw_clip_counts_the_spend_of_its_length_not_its_weight() -> None:
    """A WAV weighs about 2.7 times a recorded clip of the same words, and costs the same."""
    seconds = 60
    header = b"RIFF" + bytes(24) + (32_000).to_bytes(4, "little") + bytes(12)
    raw = header + bytes(32_000 * seconds)
    spent: list[float] = []
    with patch(_WHISPER_CLIENT, return_value=_client(_response(200, {"text": "hello there"}))):
        await transcribe_audio(_settings(), raw, language="en", on_spend=spent.append)
    route = stt_routes_for("en")[0]
    recorded = speech_service.clip_spend(route, 12_000 * seconds)
    assert spent == [pytest.approx(recorded, rel=0.01)]


@pytest.mark.asyncio
async def test_a_live_talk_clip_whisper_hears_in_a_language_it_misreads_goes_on_to_gemini():
    """Amharic said with the app in English: Whisper wrote it in Latin letters and called it
    Swahili (S23, 2026-12-18). Its text is dropped and Gemini reads the clip."""
    openrouter = _client(
        _response(200, {"text": "Salam. Adisa Baba ya Ethiopia", "language": "sw"}),
        _response(200, {"text": "ሰላም አዲስ አበባ"}),
    )
    with patch(_WHISPER_CLIENT, return_value=openrouter):
        text = await transcribe_audio(
            _settings(),
            b"audio-bytes",
            language="en",
            routes=speech_service.live_talk_routes("en"),
        )

    assert text == "ሰላም አዲስ አበባ"
    whisper, gemini = (call.kwargs["json"] for call in openrouter.post.call_args_list)
    assert whisper["model"] == "openai/whisper-large-v3-turbo"
    assert whisper["response_format"] == "verbose_json"
    assert gemini["model"] == "google/gemini-3.5-transcribe"
    assert "response_format" not in gemini


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"text": "Hola, ¿qué tal?", "language": "es"}, "Hola, ¿qué tal?"),
        ({"text": "Hello there", "language": "EN"}, "Hello there"),
        ({"text": "Hello there"}, "Hello there"),
        ({"text": "", "language": "sw"}, ""),
    ],
)
async def test_whisper_keeps_a_clip_in_its_languages_with_none_named_or_silent(body, expected):
    client = _client(_response(200, body))
    with patch(_WHISPER_CLIENT, return_value=client):
        text = await transcription_gateway.transcribe_via_openrouter(
            _settings(),
            b"audio-bytes",
            filename="speech.m4a",
            model="openai/whisper-large-v3-turbo",
            heard_in=frozenset({"en", "es"}),
        )
    assert text == expected
