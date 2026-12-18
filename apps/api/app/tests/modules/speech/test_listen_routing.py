"""Listen (a reply played aloud) by the text's language: Kokoro on OpenRouter for English,
Spanish, French, Hindi and Portuguese, Gemini Flash-Lite TTS for the rest and for a text whose
language is unclear, Gemini again when Kokoro fails twice (and Gemini Flash when Flash-Lite
does); one reading keeps its lead's voice to the end; and the reply voice the user picked is
the one heard. Live talk speaks through the same seam.
"""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import fakeredis.aioredis
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.models import model_catalog
from app.models.schemas.auth import UserOut, UserUpdate
from app.models.voice_catalog import picker_voices, voice_for
from app.modules.speech.schemas import ListenReading, SpeechTtsIn
from app.modules.speech.service import ListenClip, listen_plan, synthesize_speech
from app.modules.speech.text_language import _WORDS, lead_language, text_language
from app.tests.api_support import api_user, app_with_user

FIXTURE = Path(__file__).resolve().parents[6] / "docs" / "fixtures" / "reply_voices.json"
_OPENROUTER = "app.gateways.openrouter_speech_gateway.get_pooled_client"
_GEMINI = "app.modules.speech.service.gemini_speech_gateway.synthesize_via_gemini"

SPANISH = "Claro, aquí tienes la respuesta: el agua hierve a cien grados y es muy fácil de medir."
FRENCH = "Bien sûr, voici la réponse : l'eau bout à cent degrés et c'est très facile à mesurer."
PORTUGUESE = "Claro, aqui está a resposta: a água ferve a cem graus e isso é muito fácil de medir."
ENGLISH = "Sure, here is the answer: water boils at one hundred degrees and it is easy to measure."
HINDI = "ज़रूर, यह रहा जवाब: पानी सौ डिग्री पर उबलता है और इसे मापना आसान है।"
RUSSIAN = "Конечно, вот ответ: вода кипит при ста градусах, и это легко измерить."
AMHARIC = "እርግጥ ነው፣ መልሱ ይህ ነው፦ ውሃ በመቶ ዲግሪ ይፈላል።"
TURKISH = "Tabii, işte cevap: su yüz derecede kaynar ve bunu ölçmek çok kolaydır."
ITALIAN = (
    "Certo, ecco la risposta: l'acqua bolle a cento gradi ed è molto facile da misurare per tutti."
)
GERMAN = "Natürlich, hier ist die Antwort: Wasser kocht bei hundert Grad und das ist nicht schwer."


@pytest.mark.parametrize(
    "text, language",
    [
        (ENGLISH, "en"),
        ("Hello! How can I help you today?", "en"),
        (SPANISH, "es"),
        ("¿Qué tal? Hoy está muy bien el día.", "es"),
        (FRENCH, "fr"),
        (PORTUGUESE, "pt"),
        ("Você pode me dizer onde fica a estação? Não sei o caminho.", "pt"),
        # Words two languages write are in no list (review, 2026-11-24): "mais" (fr, pt),
        # "dos" (es, pt); a single letter is no word ("y" in "il y a", and a variable).
        ("Você pode usar mais água.", "pt"),
        ("Hay dos soluciones: primero hay que sumar las ecuaciones, luego restar.", "es"),
        ("Il y a deux solutions et elles sont simples.", "fr"),
        (HINDI, "hi"),
        (RUSSIAN, "ru"),
        (AMHARIC, "am"),
        (TURKISH, "tr"),
        # No clear language: Gemini reads these.
        ("Hello", None),
        ("x = 3.5, y = 4", None),
        ("", None),
        ("The word for water in Russian is вода, said vah-DAH.", None),
        ("Python और API दोनों सीखने के लिए अच्छे हैं, Python से शुरू करें।", None),
    ],
)
def test_text_language_names_only_a_plain_language(text: str, language: str | None) -> None:
    assert text_language(text) == language


def test_no_word_is_in_two_languages_lists() -> None:
    seen: dict[str, str] = {}
    shared = []
    for language, words in _WORDS.items():
        shared += [(word, seen[word], language) for word in words if word in seen]
        seen.update(dict.fromkeys(words, language))
    assert shared == []


@pytest.mark.parametrize("text", [ITALIAN, GERMAN])
def test_a_language_kokoro_reads_but_the_app_has_not_is_never_read_as_one_it_has(
    text: str,
) -> None:
    # Italian and German are listed only so that they are never Spanish, French or
    # Portuguese: Kokoro's voice of one of those would mispronounce every word.
    assert text_language(text) not in {"en", "es", "fr", "pt", "hi"}


KOKORO, LITE, FLASH = (
    "speech-tts-kokoro-model",
    "speech-tts-gemini-lite-model",
    "speech-tts-gemini-model",
)
WAV = (b"RIFFgemini", "audio/wav")


def _gemini(*results: tuple[bytes, str] | None) -> AsyncMock:
    """Gemini's gateway, answering each try in turn (the last answer from then on)."""
    answers = list(results or (WAV,))

    async def answer(*_args: Any, **_kwargs: Any) -> tuple[bytes, str] | None:
        return answers.pop(0) if len(answers) > 1 else answers[0]

    return AsyncMock(side_effect=answer)


@pytest.mark.parametrize(
    "clip, reading",
    [
        # A clip of numbers or a name, a clip in another language or script, and one whose
        # language is unclear: each plays in the voice its reading's lead chose.
        ("1, 2, 3 y 4.", ListenReading(alias=KOKORO, language="es")),
        ("Paris, 2.1 million (2023).", ListenReading(alias=KOKORO, language="en")),
        (SPANISH, ListenReading(alias=KOKORO, language="en")),
        ("Moscú se escribe Москва.", ListenReading(alias=KOKORO, language="es")),
        ("Hello", ListenReading(alias=KOKORO, language="en")),
        (ENGLISH, ListenReading(alias=LITE, language=None)),
        (ENGLISH, ListenReading(alias=LITE, language="en")),
        (RUSSIAN, ListenReading(alias=LITE, language="ru")),
    ],
)
def test_a_rest_clip_keeps_its_readings_voice_whatever_its_words_read_as(
    clip: str, reading: ListenReading
) -> None:
    spoken, aliases = listen_plan(_keys(), clip, "en-US", reading)
    assert (spoken, aliases[0]) == (reading.language, reading.alias)
    # Its last backup is an any-language model, never a voice of the clip's own language.
    assert aliases[-1] == FLASH


@pytest.mark.parametrize(
    "reading",
    [
        None,
        # This server cannot honour these: no such model, or one that does not read it.
        ListenReading(alias="speech-tts-gone-model", language="es"),
        ListenReading(alias=KOKORO, language="ru"),
    ],
)
def test_a_clip_with_no_reading_it_can_keep_decides_by_its_text(
    reading: ListenReading | None,
) -> None:
    assert listen_plan(_keys(), SPANISH, "en-US", reading) == ("es", [KOKORO, LITE, FLASH])


def test_without_an_openrouter_key_no_voice_engine_is_planned() -> None:
    """Kokoro and Gemini both read through OpenRouter: without its key nothing can."""
    reading = ListenReading(alias=KOKORO, language="en")
    assert listen_plan(_keys(openrouter_api_key=""), ENGLISH, "en", reading)[1] == []


@pytest.mark.parametrize(
    "reading",
    [
        {"alias": "", "language": "en"},
        {"alias": KOKORO, "language": "english"},
        {"alias": KOKORO, "language": "EN"},
        {"alias": "x" * 65, "language": None},
    ],
)
def test_a_reading_the_phone_sends_is_validated(reading: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        SpeechTtsIn.model_validate({"text": "hi", "part": "rest", "reading": reading})


# Plain English a homework reply is made of, too short or too plain to name English by its
# words (the simulator, 2026-11-24: 3 of 7 everyday sentences went to the any-language voice).
PLAIN_ENGLISH = [
    "Given: x + y = 5 and x − y = −1. Required: x and y. Solution: add the equations to get "
    "2x = 4, so x = 2.",
    "Photosynthesis turns light energy into chemical energy stored in glucose.",
    "Divide both sides by 3.",
    "Newton's second law says force equals mass times acceleration, F = ma.",
]


# English leads of STEM, money and recipe replies: words other lists once held ("per",
# "pour", "die", "Los Angeles") made them read as no language, and the whole reply went to the any-language voice.
ENGLISH_LEADS = [
    "The speed is 20 meters per second, so per minute it's 1200 meters in total.",
    "Pour the batter into the pan and bake for 25 minutes at 180 degrees.",
    "Pour 200 ml of milk per cup of flour, then whisk until smooth.",
    "A cell will die without oxygen, and the den of the problem is the enzyme.",
    "Ben earns $15 per hour, so in a 40-hour week he makes $600 before tax.",
    "Your monthly payment on a $20,000 loan at 6% for 5 years is about $387.",
    "Interest is charged per month, so the card's 24% APR is 2% each month.",
    "The flight from Los Angeles to Las Vegas takes about an hour.",
    "Notre-Dame is in Paris, and São Paulo is the largest city in Brazil.",
    "Add salt and pepper, then let the soup simmer for 10 minutes.",
    "Na and Cl ions form sodium chloride, which dissolves in water.",
    "The voltage is 12 V and the current is 3 A, so the resistance is 4 Ω.",
    "Mix the dough with your hands, cover it and let it rise for an hour.",
    "Divide the total by the number of people: $90 split three ways is $30 each.",
    "The derivative of x² is 2x, so the slope at x = 3 is 6.",
    "Et al. means and others, as in Smith et al. (2020).",
    "The au pair works 30 hours a week and gets $200 per week.",
    "Mit and von are German words, but this sentence is in English.",
    "Ho ho ho, said Santa, and the elves laughed per tradition.",
    "Photosynthesis needs light, water and carbon dioxide to make glucose.",
]


@pytest.mark.parametrize("lead", ENGLISH_LEADS)
def test_an_english_lead_plays_in_english(lead: str) -> None:
    assert text_language(lead) in (None, "en")
    assert lead_language(lead, "en-US") == "en"


@pytest.mark.parametrize("clip", PLAIN_ENGLISH)
def test_plain_english_plays_in_the_app_language(clip: str) -> None:
    assert lead_language(clip, "en-US") == "en"


@pytest.mark.parametrize(
    "clip, app, language",
    [
        # Nothing contests the app's language: it plays in it.
        ("Hay dos soluciones: x = 2 y x = 3.", "es", "es"),
        ("Claro, eu explico com palavras e um exemplo simples.", "pt-BR", "pt"),
        ("Visit example.com for the details.", "en", "en"),
        ("Na + Cl gives NaCl.", "en", "en"),
        ("x + y = 5", "fr", "fr"),
        # Another language's words contest it: Gemini reads the clip.
        ("Claro, eu explico com palavras e um exemplo simples.", "en", None),
        ("Divide both sides by 3.", "es", None),
        ("Bonjour is good morning in French.", "en", None),
        # The clip's script is not the app language's: its own language, or none.
        ("Divide both sides by 3.", "hi", None),
        ("Москва", "en", "ru"),
        ("Python and Москва", "en", None),
        (
            "Water in Chinese is 水 (shuǐ), and it is one of the first characters most learners "
            "pick up.",
            "en",
            None,
        ),
        # No app language, or one Kokoro does not read (Gemini reads it either way).
        ("Divide both sides by 3.", None, None),
        ("Divide both sides by 3.", "ru", None),
    ],
)
def test_an_unclear_clip_takes_the_app_language_only_when_nothing_contests_it(
    clip: str, app: str | None, language: str | None
) -> None:
    assert lead_language(clip, app) == language


def test_kokoro_reads_its_five_app_languages_and_gemini_the_rest() -> None:
    for language in ("en", "es", "fr", "hi", "pt"):
        assert model_catalog.read_aloud_aliases(language) == (KOKORO, LITE, FLASH)
    unclear: tuple[str | None, ...] = ("ru", "tr", "am", None, "de")
    for other in unclear:
        assert model_catalog.read_aloud_aliases(other) == (LITE, FLASH)
    kokoro = model_catalog.get(KOKORO)
    assert (kokoro.provider, kokoro.api_key_field) == ("openrouter", "openrouter_api_key")
    assert model_catalog.openrouter_slug(KOKORO) == "hexgrad/kokoro-82m"
    lite, flash = "google/gemini-3.8-flash-lite-tts", "google/gemini-3.8-flash-tts"
    for alias, model in ((LITE, lite), (FLASH, flash)):
        gemini = model_catalog.get(alias)
        # Gemini's voices are read through OpenRouter too: no Google key (2026-12-18).
        assert (gemini.provider, gemini.api_key_field) == ("gemini", "openrouter_api_key")
        assert model_catalog.openrouter_slug(alias) == model


def test_the_engine_for_a_language_is_one_setting() -> None:
    """The per-language engine is a setting: Kokoro asked to read Russian, which it cannot,
    gives way to the default engine; a language moved to Gemini skips Kokoro."""
    engines = {"en": LITE, "ru": KOKORO}
    with patch("app.core.config.get_settings") as current:
        current.return_value = Settings(speech_tts_engine_by_language=engines)
        assert model_catalog.read_aloud_aliases("en") == (LITE, FLASH)
        assert model_catalog.read_aloud_aliases("ru") == (LITE, FLASH)
    defaults = Settings().speech_tts_engine_by_language
    assert set(defaults.values()) <= model_catalog.known_ids()
    assert Settings().speech_tts_engine_default in model_catalog.known_ids()


def _fixture() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(FIXTURE.read_text())
    return data


@pytest.mark.parametrize("language", ["en", "es", "fr", "hi", "pt", "ru", "tr", "am"])
def test_the_reply_voice_picker_matches_the_shared_fixture(language: str) -> None:
    data = _fixture()
    listed = data["languages"][language]
    expected = data["gemini"] if listed == "gemini" else listed
    assert [{"id": v.id, "female": v.female} for v in picker_voices(language)] == expected


def test_reply_voice_defaults_and_swaps_match_the_shared_fixture() -> None:
    for case in _fixture()["defaults"]:
        alias = model_catalog.read_aloud_aliases(case["language"])[0]
        heard = voice_for(alias, case["language"], case["reply_voice"])
        assert heard == case["plays"], case


def test_a_picked_reply_voice_is_the_one_heard() -> None:
    assert voice_for(KOKORO, "en", "bm_george") == "bm_george"
    assert voice_for(LITE, "ru", "charon") == "charon"
    # Kokoro failed on an English clip: Gemini reads it in a voice of the same gender.
    assert voice_for(LITE, "en", "bm_george") == "puck"
    assert voice_for(FLASH, "en", "af_bella") == "kore"
    # Never picked: the list's first voice.
    assert voice_for(KOKORO, "en", None) == "af_heart"
    assert voice_for(LITE, "ru", None) == picker_voices("ru")[0].id == "kore"


def _response(content: bytes, content_type: str, status: int = 200) -> MagicMock:
    response = MagicMock()
    response.status_code = status
    response.content = content
    response.text = "" if status < 400 else '{"error":{"message":"upstream"}}'
    response.headers = {"content-type": content_type}
    response.raise_for_status = MagicMock()
    return response


def _client(response: MagicMock) -> AsyncMock:
    client = AsyncMock()
    client.post = AsyncMock(return_value=response)
    return client


def _keys(openrouter_api_key: str = "or-test") -> Settings:
    return Settings(openrouter_api_key=openrouter_api_key, mock_llm_enabled=False)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text, voice", [(SPANISH, "ef_dora"), (HINDI, "hf_alpha"), (FRENCH, "ff_siwis")]
)
async def test_a_kokoro_language_plays_through_openrouter_as_mp3(text: str, voice: str) -> None:
    openrouter = _client(_response(b"ID3kokoro", "audio/mpeg"))
    gemini = _gemini()
    played: list[ListenClip] = []
    with patch(_OPENROUTER, return_value=openrouter), patch(_GEMINI, gemini):
        result = await synthesize_speech(
            _keys(), text, reply_voice="af_bella", on_played=played.append
        )
    assert result == (b"ID3kokoro", "audio/mpeg")
    gemini.assert_not_awaited()
    url = openrouter.post.call_args.args[0]
    body = openrouter.post.call_args.kwargs["json"]
    assert url == "https://openrouter.ai/api/v1/audio/speech"
    assert openrouter.post.call_args.kwargs["headers"]["Authorization"] == "Bearer or-test"
    assert body["model"] == "hexgrad/kokoro-82m"
    assert body["voice"] == voice  # af_bella's gender in the text's own language
    assert body["response_format"] == "mp3"
    assert body["provider"]["order"] == ["deepinfra"]
    assert body["provider"]["data_collection"] == "deny"
    (clip,) = played
    assert clip.alias == KOKORO
    assert clip.usd == pytest.approx(len(" ".join(text.split())) * 4.0 / 1_000_000)
    assert clip.reading == ListenReading(alias=KOKORO, language=text_language(text))


@pytest.mark.asyncio
@pytest.mark.parametrize("text", [RUSSIAN, TURKISH, AMHARIC, "Hello"])
async def test_other_languages_and_unclear_text_play_through_gemini(text: str) -> None:
    """Amharic read aloud by tts-1 was unintelligible (2026-12-15): Gemini reads it now."""
    openrouter = _client(_response(b"ID3kokoro", "audio/mpeg"))
    gemini = _gemini()
    played: list[ListenClip] = []
    with patch(_OPENROUTER, return_value=openrouter), patch(_GEMINI, gemini):
        result = await synthesize_speech(_keys(), text, on_played=played.append)
    assert result == WAV
    openrouter.post.assert_not_called()
    kwargs = gemini.call_args.kwargs
    # Never picked: the first voice.
    assert (kwargs["model"], kwargs["voice"]) == ("google/gemini-3.8-flash-lite-tts", "kore")
    (clip,) = played
    assert clip.usd == pytest.approx(len(text) * 11.0 / 1_000_000)
    assert clip.reading.alias == LITE  # the rest of the reply stays on Gemini


@pytest.mark.asyncio
@pytest.mark.parametrize("clip", PLAIN_ENGLISH)
async def test_a_plain_english_lead_plays_on_kokoro_in_the_voice_picked(clip: str) -> None:
    openrouter = _client(_response(b"ID3kokoro", "audio/mpeg"))
    gemini = _gemini()
    played: list[ListenClip] = []
    with patch(_OPENROUTER, return_value=openrouter), patch(_GEMINI, gemini):
        result = await synthesize_speech(
            _keys(), clip, language="en-US", reply_voice="am_puck", on_played=played.append
        )
    assert result == (b"ID3kokoro", "audio/mpeg")
    gemini.assert_not_awaited()
    assert openrouter.post.call_args.kwargs["json"]["voice"] == "am_puck"
    assert played[0].reading == ListenReading(alias=KOKORO, language="en")


@pytest.mark.asyncio
async def test_a_rest_clip_of_numbers_plays_in_its_replys_kokoro_voice() -> None:
    openrouter = _client(_response(b"ID3kokoro", "audio/mpeg"))
    gemini = _gemini()
    with patch(_OPENROUTER, return_value=openrouter), patch(_GEMINI, gemini):
        result = await synthesize_speech(
            _keys(),
            "1, 2, 3 y 4.",
            reply_voice="af_heart",
            reading=ListenReading(alias=KOKORO, language="es"),
        )
    assert result == (b"ID3kokoro", "audio/mpeg")
    gemini.assert_not_awaited()
    assert openrouter.post.call_args.kwargs["json"]["voice"] == "ef_dora"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kokoro",
    [
        _response(b"", "application/json", status=502),
        _response(b"", "audio/mpeg"),
        _response(b'{"error":1}', "application/json"),
    ],
)
async def test_a_kokoro_failure_twice_falls_back_to_gemini(kokoro: MagicMock) -> None:
    openrouter = _client(kokoro)
    gemini = _gemini()
    calls: list[str] = []
    played: list[ListenClip] = []
    with patch(_OPENROUTER, return_value=openrouter), patch(_GEMINI, gemini):
        result = await synthesize_speech(
            _keys(),
            ENGLISH,
            reply_voice="am_michael",
            on_call=lambda: calls.append("call"),
            on_played=played.append,
        )
    assert result == WAV
    assert gemini.call_args.kwargs["voice"] == "puck"
    assert calls == ["call"]
    # Kokoro had its second try first: one failure does not change the voice.
    assert openrouter.post.await_count == 2
    # Gemini played it, and says so: the reading's rest clips stay on it, in the same voice.
    assert [clip.reading for clip in played] == [ListenReading(alias=LITE, language="en")]


@pytest.mark.asyncio
async def test_a_kokoro_failure_once_is_retried_on_kokoro() -> None:
    openrouter = AsyncMock()
    openrouter.post = AsyncMock(
        side_effect=[
            _response(b"", "application/json", status=502),
            _response(b"ID3k", "audio/mpeg"),
        ]
    )
    gemini = _gemini()
    played: list[ListenClip] = []
    reading = ListenReading(alias=KOKORO, language="en")
    with patch(_OPENROUTER, return_value=openrouter), patch(_GEMINI, gemini):
        result = await synthesize_speech(
            _keys(), "And that is all.", reading=reading, on_played=played.append
        )
    assert result == (b"ID3k", "audio/mpeg")
    gemini.assert_not_awaited()
    assert [clip.reading for clip in played] == [reading]


@pytest.mark.asyncio
async def test_a_reading_that_fell_back_stays_on_gemini_and_its_backup_is_gemini_flash() -> None:
    openrouter = _client(_response(b"ID3kokoro", "audio/mpeg"))
    gemini = _gemini(None, WAV)
    backup = ListenReading(alias=LITE, language="en")
    played: list[ListenClip] = []
    with patch(_OPENROUTER, return_value=openrouter), patch(_GEMINI, gemini):
        # Kokoro is never asked again in this reading, though the clip is plain English.
        assert await synthesize_speech(_keys(), ENGLISH, reading=backup) == WAV
        # Flash-Lite fails twice: Flash reads the clip, and the reading moves to it.
        gemini.side_effect = None
        gemini.return_value = None
        failing = AsyncMock(side_effect=[None, None, WAV])
        with patch(_GEMINI, failing):
            assert (
                await synthesize_speech(_keys(), ENGLISH, reading=backup, on_played=played.append)
                == WAV
            )
    openrouter.post.assert_not_called()
    assert gemini.await_count == 2
    assert [call.kwargs["model"] for call in failing.await_args_list] == [
        "google/gemini-3.8-flash-lite-tts",
        "google/gemini-3.8-flash-lite-tts",
        "google/gemini-3.8-flash-tts",
    ]
    assert [clip.reading for clip in played] == [ListenReading(alias=FLASH, language="en")]


@pytest.mark.asyncio
async def test_a_clip_every_engine_fails_gets_no_audio() -> None:
    with (
        patch(_OPENROUTER, return_value=_client(_response(b"", "application/json", status=500))),
        patch(_GEMINI, AsyncMock(return_value=None)) as gemini,
    ):
        assert await synthesize_speech(_keys(), ENGLISH) is None
    assert gemini.await_count == 4


@pytest.mark.asyncio
async def test_a_kokoro_timeout_falls_back_to_gemini() -> None:
    openrouter = AsyncMock()
    openrouter.post = AsyncMock(side_effect=TimeoutError())
    with patch(_OPENROUTER, return_value=openrouter), patch(_GEMINI, _gemini()):
        assert await synthesize_speech(_keys(), ENGLISH) == WAV


@pytest.mark.asyncio
async def test_a_hanging_provider_gets_no_try_past_the_clips_deadline() -> None:
    async def hang(*_args: Any, **_kwargs: Any) -> tuple[bytes, str]:
        await asyncio.sleep(5)
        return WAV

    gemini = AsyncMock(side_effect=hang)
    backup = ListenReading(alias=LITE, language="en")
    with (
        patch(_OPENROUTER, return_value=_client(_response(b"ID3kokoro", "audio/mpeg"))),
        patch(_GEMINI, gemini),
        patch("app.modules.speech.service.LISTEN_CLIP_DEADLINE_SECONDS", 0.05),
    ):
        # The phone would have given up: no second try, no answer it will not hear.
        assert await synthesize_speech(_keys(), ENGLISH, reading=backup) is None
    assert gemini.await_count == 1


@pytest.mark.asyncio
async def test_without_an_openrouter_key_nothing_is_read_aloud() -> None:
    openrouter = _client(_response(b"ID3kokoro", "audio/mpeg"))
    gemini = _gemini()
    with patch(_OPENROUTER, return_value=openrouter), patch(_GEMINI, gemini):
        assert await synthesize_speech(_keys(openrouter_api_key=""), SPANISH) is None
    openrouter.post.assert_not_called()
    gemini.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text, spoken",
    [
        ("Great job 🎉. Next, try 🌱 planting.", "Great job. Next, try planting."),
        ("🍅 Tomato\n🎯 Direct hit\n📵 No phones", "Tomato Direct hit No phones"),
        ("Es fascinante, planta 🌱. ¡Sigue así! 💪", "Es fascinante, planta. ¡Sigue así!"),
    ],
)
async def test_no_voice_is_given_an_emoji(text: str, spoken: str) -> None:
    """Kokoro reads an emoji by its name ("party popper", "planta joven"): none reaches a voice."""
    openrouter = _client(_response(b"ID3kokoro", "audio/mpeg"))
    gemini = _gemini()
    played: list[ListenClip] = []
    with patch(_OPENROUTER, return_value=openrouter), patch(_GEMINI, gemini):
        await synthesize_speech(_keys(), text, language="en", on_played=played.append)
    asked = (
        openrouter.post.call_args.kwargs["json"]["input"]
        if openrouter.post.called
        else gemini.call_args.args[1]
    )
    assert asked == spoken
    (clip,) = played
    price = model_catalog.get(clip.alias).usd_per_m_chars or 0.0
    assert clip.usd == pytest.approx(len(spoken) * price / 1_000_000)


@pytest.mark.asyncio
async def test_a_clip_of_emoji_alone_asks_no_voice() -> None:
    with patch(_OPENROUTER) as openrouter, patch(_GEMINI) as gemini:
        assert await synthesize_speech(_keys(), "🎉 🎈🥳") is None
    openrouter.assert_not_called()
    gemini.assert_not_called()


@pytest.mark.asyncio
async def test_without_any_key_kokoro_languages_get_no_audio() -> None:
    settings = Settings(openrouter_api_key="", mock_llm_enabled=False)
    with patch(_OPENROUTER) as openrouter, patch(_GEMINI) as gemini:
        assert await synthesize_speech(settings, SPANISH) is None
    openrouter.assert_not_called()
    gemini.assert_not_called()


def _post_tts(client: TestClient, text: str, **extra: Any) -> Any:
    return client.post(
        "/speech/tts", headers={"Authorization": "Bearer tok"}, json={"text": text, **extra}
    )


def test_a_reply_keeps_its_leads_voice_and_every_clip_is_paid_for() -> None:
    user = api_user(plan="pro", reply_voice="em_alex")
    client = TestClient(app_with_user(user))
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    calls: list[dict[str, Any]] = []

    async def synth(_settings: Any, text: str, **kwargs: Any) -> tuple[bytes, str]:
        calls.append(kwargs)
        kwargs["on_played"](ListenClip(KOKORO, "es", len(text) * 4e-6))
        return b"mp3", "audio/mpeg"

    spend = AsyncMock()
    with (
        patch("app.modules.speech.api.get_redis_client", return_value=fake_redis),
        patch("app.modules.speech.api.speech_service.synthesize_speech", synth),
        patch("app.modules.speech.api.quota_service.record_voice_spend", spend),
    ):
        lead = _post_tts(client, SPANISH, part="lead")
        reading = lead.json()["reading"]
        rest = _post_tts(
            client, "1, 2, 3 y 4.", part="rest", lead_hash=lead.json()["lead_hash"], reading=reading
        )
    assert lead.status_code == rest.status_code == 200
    assert reading == {"alias": KOKORO, "language": "es"}
    assert base64.b64decode(rest.json()["audio_base64"]) == b"mp3"
    first, second = calls
    assert first["reading"] is None
    assert second["reading"] == ListenReading(alias=KOKORO, language="es")
    assert second["reply_voice"] == "em_alex"
    # The rest clip took no daily slot, and its characters are still paid for.
    assert [call.args[1] for call in spend.await_args_list] == [
        pytest.approx(len(SPANISH) * 4e-6),
        pytest.approx(len("1, 2, 3 y 4.") * 4e-6),
    ]


def test_a_reading_is_honoured_without_any_record_on_the_server() -> None:
    """The reading travels with the clip: a rest clip whose lead was read on another API
    machine, or whose lead hash expired, still plays in the lead's voice."""
    client = TestClient(app_with_user(api_user(plan="pro")))
    calls: list[dict[str, Any]] = []

    async def synth(_settings: Any, _text: str, **kwargs: Any) -> tuple[bytes, str]:
        calls.append(kwargs)
        kwargs["on_played"](ListenClip(LITE, None, 0.001))
        return b"mp3", "audio/mpeg"

    with (
        patch(
            "app.modules.speech.api.get_redis_client",
            return_value=fakeredis.aioredis.FakeRedis(decode_responses=True),
        ),
        patch("app.modules.speech.api.speech_service.synthesize_speech", synth),
        patch("app.modules.speech.api.quota_service.record_voice_spend", AsyncMock()),
    ):
        reading = {"alias": LITE, "language": None}
        rest = _post_tts(client, ENGLISH, part="rest", lead_hash="expired", reading=reading)
        # A lead never takes a reading: it decides one.
        _post_tts(client, ENGLISH, part="lead", reading=reading)
    assert rest.status_code == 200
    assert rest.json()["reading"] == reading
    assert [call["reading"] for call in calls] == [ListenReading(alias=LITE, language=None), None]


def test_a_rest_clip_kokoro_failed_on_hands_the_rest_of_the_reading_to_gemini() -> None:
    client = TestClient(app_with_user(api_user(plan="pro")))
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    calls: list[dict[str, Any]] = []
    # The lead plays on Kokoro; Kokoro fails twice on rest clip 1, which Gemini plays.
    played = iter([KOKORO, LITE, LITE])

    async def synth(_settings: Any, _text: str, **kwargs: Any) -> tuple[bytes, str]:
        calls.append(kwargs)
        kwargs["on_played"](ListenClip(next(played), "en", 0.001))
        return b"mp3", "audio/mpeg"

    with (
        patch("app.modules.speech.api.get_redis_client", return_value=fake_redis),
        patch("app.modules.speech.api.speech_service.synthesize_speech", synth),
        patch("app.modules.speech.api.quota_service.record_voice_spend", AsyncMock()),
    ):
        lead = _post_tts(client, ENGLISH, part="lead").json()
        lead_hash = lead["lead_hash"]
        rest = _post_tts(
            client, "And the next part.", part="rest", lead_hash=lead_hash, reading=lead["reading"]
        ).json()
        _post_tts(
            client, "The last part.", part="rest", lead_hash=lead_hash, reading=rest["reading"]
        )
    assert rest["reading"] == {"alias": LITE, "language": "en"}
    assert [call["reading"] for call in calls] == [
        None,
        ListenReading(alias=KOKORO, language="en"),
        ListenReading(alias=LITE, language="en"),
    ]


def test_the_spend_recorded_is_what_the_service_reports() -> None:
    user = api_user(plan="pro")
    client = TestClient(app_with_user(user))
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)

    async def synth(*_args: Any, on_played: Any = None, **_kwargs: Any) -> tuple[bytes, str]:
        on_played(ListenClip(LITE, None, 0.0006))
        return b"mp3", "audio/mpeg"

    spend = AsyncMock()
    with (
        patch("app.modules.speech.api.get_redis_client", return_value=fake_redis),
        patch("app.modules.speech.api.speech_service.synthesize_speech", synth),
        patch("app.modules.speech.api.quota_service.record_voice_spend", spend),
    ):
        assert _post_tts(client, ENGLISH).status_code == 200
    spend.assert_awaited_once_with(fake_redis, pytest.approx(0.0006))


@pytest.mark.parametrize(
    "locale, picked, heard",
    [
        ("en", None, "af_heart"),
        ("ru", None, "kore"),
        ("es", "af_heart", "ef_dora"),
        ("en", "af_heart", "af_heart"),
        ("am", "puck", "puck"),
    ],
)
def test_the_account_sends_the_pick_and_the_voice_heard(
    locale: str, picked: str | None, heard: str
) -> None:
    """The phone ticks the pick and names the voice heard; never picked, the list's first
    voice."""
    out = UserOut.model_validate(api_user(locale=locale, reply_voice=picked))
    body = out.model_dump()
    assert (body["reply_voice"], body["reply_voice_heard"]) == (picked, heard)


def test_only_a_voice_a_reply_model_has_can_be_saved() -> None:
    assert UserUpdate(reply_voice="hm_psi").reply_voice == "hm_psi"
    assert UserUpdate(reply_voice=None).reply_voice is None
    assert UserUpdate(reply_voice="kore").reply_voice == "kore"
    for wrong in ("marin", "coral", "af_alloy", "Kore", ""):
        with pytest.raises(ValueError):
            UserUpdate(reply_voice=wrong)


@pytest.mark.asyncio
async def test_a_kokoro_clip_of_several_sentences_plays_whole_at_its_own_length() -> None:
    """Kokoro joins one MP3 per sentence; an iPhone stopped at the first one's Xing header, and
    with no header an Android phone played the clip ~6x too long (mostly silence)."""
    from pathlib import Path

    joined = (Path(__file__).parents[2] / "gateways/fixtures/kokoro_two_sentences.mp3").read_bytes()
    assert joined.count(b"Xing") == 2
    openrouter = _client(_response(joined, "audio/mpeg"))
    from app.core.blocking import run_blocking

    pools: list[str] = []

    async def off_the_loop(kind: Any, fn: Any, *args: Any) -> Any:
        pools.append(kind)
        return await run_blocking(kind, fn, *args)

    with (
        patch(_OPENROUTER, return_value=openrouter),
        patch(_GEMINI, _gemini()),
        patch("app.gateways.openrouter_speech_gateway.run_blocking", off_the_loop),
    ):
        result = await synthesize_speech(_keys(), SPANISH, reply_voice="af_bella")
    # The rewrite reads every byte for its checksums: never on the event loop.
    assert pools == ["audio"]
    assert result is not None
    audio, content_type = result
    assert content_type == "audio/mpeg"
    # One header, counting the whole stream: the first sentence's said only its own frames.
    assert audio.count(b"Xing") == 1 and len(audio) > len(joined) - 1000
    assert int.from_bytes(audio[25:29], "big") == len(audio)
