# Live talk: the voice chain

Live talk replaced OpenAI's `gpt-realtime-2.1` on 2026-12-15 (owner: "much much cheaper than
the live OpenAI model", and fast). It is Raylem's own chat turn, said aloud:

1. **Listen** (phone). `expo-audio` records; the phone's VAD, on the recorder's level, ends a
   turn after about 700 ms of quiet (`END_SILENCE_MS`), or at a tap. The clip (AAC) goes up
   the socket whole: the transcribers read a whole clip, so streaming it as it is recorded
   would save only its upload (a few KB), not their time.
2. **Transcribe** (server). The recorded clip's transcribers and their language routing
   (`speech.service.transcribe_audio`): Whisper large-v3 turbo for en/es/fr/pt/ru/tr,
   gpt-4o-mini-transcribe for Hindi and the fallback, gpt-4o-transcribe for Amharic.
3. **Think** (server). The words run as the chat's own turn (`chat.run_spoken_turn` over
   `stream_entry.stream_chat_response`): the same model choice, memory, history, checked
   answers, quota, spend limits and save as a typed message, with `VOICE_TURN_NOTE` beside the
   line (`chat/prompt_constants/voice.py`), on Auto's everyday lane with thinking off unless the
   read calls it maths, physics or chemistry (owner, 2026-12-17: `spoken_turn`,
   `model_routing.decided.fast_effort`), and without the features a voice cannot say (the
   worked layout, figures, charts, a lesson's card: `spoken_turn.spoken_settings`).
4. **Speak** (server). The streamed reply is cut into sentences (`speech/sentences.py`), each
   said as words (`speech/spoken_reply.py`) and sent to text-to-speech at once, up to
   `LIVE_TALK_TTS_PARALLEL` (3) side by side, the clips sent back in order
   (`speech/speech_queue.py`). Text-to-speech is Listen's one seam (`speech.service`), the
   engine per language a setting (`SPEECH_TTS_ENGINE_BY_LANGUAGE`): Kokoro for en/es/fr/hi/pt,
   Gemini 3.8 Flash-Lite TTS for ru/tr/am, backups Kokoro → Gemini Flash-Lite → Gemini Flash.
5. **Interrupt.** `interrupt` (a tap, or on Android speech over the reply) cancels every clip
   still being made, sends nothing more, and stops the reply as a typed Stop does (what was
   written is saved).

Minutes are the call's audio: each turn charges the user's speech and the reply spoken
(`services/quota/live_talk.charge_live_talk_seconds`).

## Socket protocol

Endpoint: `GET /ws/live-talk/{chat_id}` (WebSocket, `modules/speech/live_socket.py`). Every
frame is JSON text.

### Phone → server

| Frame | Fields | Meaning |
|---|---|---|
| `auth` (first, within `WS_AUTH_TIMEOUT_SECONDS`) | `token`, `client_timezone`, `language` (app locale), `model` (the alias a typed send would use; null = Auto) | Opens the call; answered `ready` or `error` |
| `turn` | `turn_id` (1-64 chars), `audio_base64`, `filename`, `speech_ms`, `ended_ms_ago` (VAD end of speech to send) | One utterance. A `turn` while a reply plays is a barge-in: the old turn is interrupted first |
| `interrupt` | | Stop the reply's voice now and the reply itself |
| `heard` | `turn_id`, `first_audio_ms` | The phone's end of speech to first audio played, logged as `live_talk_heard` |
| `ping` | | Answered `pong` |
| `end` | | Hang up: a final `status`, then the socket closes |

### Server → phone

| Frame | Fields | Meaning |
|---|---|---|
| `ready` | `remaining_seconds`, `limit_seconds` | The call may start |
| `transcript` | `turn_id`, `text` | What the user said |
| `no_speech` | `turn_id` | The clip held no words; nothing else follows for it |
| `audio` | `turn_id`, `seq`, `audio_base64`, `content_type` (`audio/mpeg` or `audio/wav`), `text` | One spoken sentence, in `seq` order |
| `turn_end` | `turn_id`, `interrupted`, `user_message`, `assistant_message` (saved rows), `remaining_seconds` | After the turn's last clip |
| `status` | `remaining_seconds`, `limit_seconds` | After `end` |
| `error` | `turn_id`, `code`, `message`, `ends_call` | A refusal; `ends_call` closes the call (`not_in_plan`, `consent_required`, `live_talk_minutes_used`, the spend caps, `quota_exceeded`, `not_found`, `unavailable`); others (`transcription_failed`, `failed`, `invalid_frame`, `speech_rate_limited`) end only the turn |

## Timing

Each turn logs `live_talk_turn`: `speech_to_transcript_ms` (the phone's VAD wait included),
`transcript_to_first_token_ms`, `first_token_to_first_sentence_ms`,
`first_sentence_to_first_audio_ms`, `speech_to_first_audio_sent_ms`, and the speech, reply audio,
STT and TTS cost; the phone's `heard` follows as `live_talk_heard`.

Measured 2026-12-15, branch API on a laptop, 12 English turns and 4 Amharic, Pro on Auto
(medians, ms): end of speech to first audio sent **3,876** in English (the VAD's 700
included; transcript 766, first token 1,581, first sentence to first audio 504) and about
**4,800** in Amharic. The chat turn's first token is most of it, and varies most (436 to
4,495 ms, by the model Auto picks); the 2 s target needs a faster first token than the chat
turn gives today.
