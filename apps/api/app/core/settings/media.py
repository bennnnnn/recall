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
    # Cloud TTS (Listen). The model by the text's language is the catalog's
    # (``ROUTING.read_aloud``); this overrides only its OpenAI model (empty → tts-1).
    speech_tts_enabled: bool = True
    speech_tts_model: str = ""
    # Turn-taking live voice: WebRTC + OpenAI gpt-realtime (not OpenRouter).
    # Its minutes per plan: monthly_live_talk_minutes, live_talk_trial_minutes (plans.py).
    speech_live_talk_enabled: bool = True
    # Operator override (OpenAI model); empty → catalog alias `live-talk-model`.
    openai_realtime_model: str = ""
    speech_realtime_voice_enabled: bool = True
    # One call runs at most this many seconds (the phone hangs up there), and a mint is
    # refused when fewer than the minimum remain of the billing month's minutes.
    live_talk_max_session_seconds: int = 900
    live_talk_min_session_seconds: int = 60
    # A call holds one lease of this many seconds, which the phone renews while it runs
    # (``/speech/live/renew``, every ``LIVE_TALK_RENEW_EVERY_SECONDS`` on the phone); the
    # server hangs up when one runs out unrenewed, so an end never reported costs at most
    # one lease (it reserved the whole session).
    live_talk_lease_seconds: int = 150

    image_generation_enabled: bool = True
    # Operator override (raw OpenRouter slug); empty → catalog alias
    # `image-gen-model`.
    image_generation_model: str = ""
