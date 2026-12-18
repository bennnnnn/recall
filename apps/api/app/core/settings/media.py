"""Voice (dictation, read-aloud, live talk) and image generation."""

from pydantic import BaseModel


class MediaSettings(BaseModel):
    speech_transcription_enabled: bool = True
    # The recorded clip's Whisper route (en/es/fr/pt/ru/tr): another of OpenRouter's Whisper
    # models (openai/whisper-large-v3, openai/whisper-1); any other value uses the catalog
    # alias `speech-stt-model`. The OpenAI routes are not overridden.
    speech_transcription_model: str = ""
    speech_rate_limit_per_minute: int = 10
    # Live dictation: the composer mic streams to an OpenAI transcription session over
    # WebRTC and the take lands in the draft at the stop (``speech.dictation``). Off, or
    # where the phone has no WebRTC, it records a clip and uploads it to /speech/transcribe.
    speech_live_dictation_enabled: bool = True
    # Operator override (OpenAI model); empty → catalog alias `speech-dictation-model`.
    speech_dictation_model: str = ""
    # The phone stops a take at 45 s; the server hangs a dictation up this long + 15 s after
    # its connect whatever the phone does, so a mic left open cannot run up cost.
    speech_dictation_max_seconds: int = 45
    # Cloud TTS: Listen (a reply read aloud) and live talk's spoken replies, through one
    # seam (``speech.tts_routing``). Which engine reads each app language is one line here;
    # a language not listed, or a text in no clear language, goes to the default engine.
    # Kokoro reads en/es/fr/hi/pt (first audio 0.43-0.55 s); Gemini 3.8 Flash-Lite TTS the
    # rest (0.35-0.40 s; tts-1 took 1.2-3.1 s and its Amharic was unintelligible), measured
    # 2026-12-15. When an engine fails, its backup in ``ROUTING.read_aloud_backups`` reads.
    speech_tts_enabled: bool = True
    speech_tts_engine_by_language: dict[str, str] = {
        "en": "speech-tts-kokoro-model",
        "es": "speech-tts-kokoro-model",
        "fr": "speech-tts-kokoro-model",
        "hi": "speech-tts-kokoro-model",
        "pt": "speech-tts-kokoro-model",
        "ru": "speech-tts-gemini-lite-model",
        "tr": "speech-tts-gemini-lite-model",
        "am": "speech-tts-gemini-lite-model",
    }
    speech_tts_engine_default: str = "speech-tts-gemini-lite-model"
    # Live talk: the user's turn is transcribed, answered by the chat's own turn and spoken
    # sentence by sentence as the reply streams (``speech.live_socket``). Its minutes per
    # plan: monthly_live_talk_minutes, live_talk_trial_minutes (plans.py), counted from the
    # call's audio (the user's speech and the reply spoken).
    speech_live_talk_enabled: bool = True
    # The phone starts no call with fewer than this many seconds of the month's minutes left
    # (``/speech/live``); the server refuses a call or turn only with none left.
    live_talk_min_session_seconds: int = 60
    # Sentences spoken at once: the clips of one reply made side by side, played in order.
    live_talk_tts_parallel: int = 3
    # On, live talk transcribes as the user speaks: one OpenAI session for the whole call, on
    # the dictation model (``speech.live_listen``). Off (owner, 2026-12-18), each utterance is
    # recorded and transcribed whole, Whisper or Gemini (``speech.service.live_talk_routes``): the
    # session cost $0.017 a minute of the call, silence included, and wrote Portuguese and
    # Amharic wrong; a clip bills only what was said, about a second later. On iOS the session
    # also heard the user over Raylem's voice; with clips a tap interrupts, as on Android.
    live_talk_live_transcription_enabled: bool = False

    image_generation_enabled: bool = True
    # Operator override (raw OpenRouter slug); empty → catalog alias
    # `image-gen-model`.
    image_generation_model: str = ""
