# Live talk: the voice chain

Live talk replaced OpenAI's `gpt-realtime-2.1` on 2026-12-15 (owner: "much much cheaper than
the live OpenAI model", and fast). It is Raylem's own chat turn, said aloud:

1. **Listen** (phone). The phone's VAD ends a turn after about 550 ms of quiet
   (`END_SILENCE_MS`). In a dev build the call opens one transcription session
   for the whole call (owner, 2026-12-17; below), and the words are written as the user
   speaks: at the turn's end the phone commits it, waits for its final text (about half a
   second) and sends the text up the socket. Where that session cannot open (Expo Go, the iOS
   Simulator, the server refused), or is off (the default), the phone streams its own
   microphone (`expo-audio`'s `AudioStream`, 16 kHz PCM: `liveStreamEar.ts`): what the user said
   goes up at each 250 ms pause (`early`), so it is being transcribed while the VAD still waits,
   and the turn that follows names it. The words so far come back (`words`) and show in the chat
   as the user's line, which the transcript then completes; words never sent as a turn (muted,
   hung up) leave it. A phone that cannot stream its microphone, or whose
   transcription session fails mid-call, records each
   turn, and the clip (AAC) goes up whole (`liveEar.ts`).
2. **Transcribe.** A text turn is already written. A clip is transcribed on the server by the
   recorded clip's transcribers and their language routing (`speech.service.transcribe_audio`):
   Whisper large-v3 turbo for en/es/fr/pt/ru/tr, Gemini 3.5 Transcribe for Amharic and Hindi ("The
   call's transcriber" below).
3. **Think** (server). The words run as the chat's own turn (`chat.run_spoken_turn` over
   `stream_entry.stream_chat_response`): the same model choice, memory, history, checked
   answers, quota, spend limits and save as a typed message, with `VOICE_TURN_NOTE` in the
   user's line of each model call (`chat/prompt_constants/voice.py`,
   `prompt_inject.with_note_in_user_line`; the prompt kept, which the read, the search's query
   and finalize use, holds only the user's words), on Auto's everyday lane with thinking off unless the
   read calls it maths, physics or chemistry (owner, 2026-12-17: `spoken_turn`,
   `model_routing.decided.fast_effort`), and without the features a voice cannot say (the
   worked layout, figures, charts, a lesson's card, a painted picture or looked-up photo in
   place of the reply: `spoken_turn.spoken_settings`), nor the finalize passes that would
   rewrite words already said (a formal reading's value, a cut claim, a practice key): the
   saved reply is what was heard. What is checked before it speaks stays.
   Each sentence is put to the saved reply's own prompt-leak pass before it is said
   (`speech/spoken_gate.py`), and when a denial or a quoted prompt is taken back and asked
   again, the clips not yet sent go too (`SpokenReply.retract`). What the model says before it
   searches ("Let me check the latest scores.") is still said, so the search is not a silence.
4. **Speak** (server). The streamed reply is cut into sentences (`speech/sentences.py`), each
   said as words (`speech/spoken_reply.py`) and sent to text-to-speech at once, up to
   `LIVE_TALK_TTS_PARALLEL` (3) side by side, the clips sent back in order
   (`speech/speech_queue.py`). Text-to-speech is Listen's one seam (`speech.service`), the
   engine per language a setting (`SPEECH_TTS_ENGINE_BY_LANGUAGE`): Kokoro for en/es/fr/hi/pt,
   Gemini 3.8 Flash-Lite TTS for ru/tr/am, backups Kokoro → Gemini Flash-Lite → Gemini Flash.
5. **Interrupt.** `interrupt` (a tap, or, on iOS with the call's transcriber, speech over
   the reply: its voice-processing mic cancels the phone's own voice) cancels every clip still
   being made, sends nothing more, and stops the reply as a typed Stop does (what was written
   is saved). Android does not listen while Raylem speaks (owner, 2026-12-18): its WebRTC echo
   canceller does not hear expo-audio's playback, so on the S23 the mic took Raylem's own words
   for the user's and the call answered itself (`liveVad.hearsOverReply`); there, and with the
   recorded-clip ear on every phone, a tap interrupts. A turn sent
   over a reply waits for that reply to stop and save before it starts.

Minutes are the call's audio: each turn charges the user's speech and the reply spoken
(`services/quota/live_talk.charge_live_talk_seconds`), whether the turn finishes or fails. The
server sends clips far ahead of the phone, so an interrupted reply charges no more of its voice
than has played since it began: when the phone says its first clip started (`heard`), held
between that clip's sending and 4 s after it, or the sending without word from the phone
(`SpokenReply.spoken_seconds`). A reply already sent and charged whole gets the rest back when
the user cuts it off (`quota.refund_live_talk_seconds`), one the minutes stopped included. A
reply never runs past the month's minutes: the clip that would pass them is not sent and the
reply stops there, as a typed Stop, and the call ends once its voice has played. A turn whose
speech alone uses the rest is refused (`live_talk_minutes_used`). A clip's speech is the
phone's length held to what its size allows, less the quiet the phone says came before the
speech (`lead_ms`, held to 41 s: a listen of 20 s with 1 s said is 1 s, not 10), and never
less than its transcript takes to say (25 characters a second), whatever the phone says; a text turn's, the phone's length held to at
least what its words take to say (25 characters a second) and at most the time since the turn
before it (and two minutes).

A piece with no letter or digit (a rule line, a lone "…") is not sent to be said. A clip the
engines could not make is made once more when that failure came within 10 s
(`RETRY_FAILED_WITHIN_SECONDS`; a slower one has already spent the engines' deadlines and
backups); failing again, or failing slowly, the voice stops there
rather than skip a sentence and say the ones after it (a worked answer heard without its middle
step misleads), and `turn_end` carries `voice_cut_short`, so the phone says the rest is in the
chat. A clip's audio is let go as soon as it is sent (`speech_queue.py`).

A Gemini voice (Amharic, Russian, Turkish) is asked for the reply whole, up to 400 characters at a
time, not sentence by sentence, so the ask waits for the reply to be written: its one voice ran from 130 to 286 Hz between requests, a man's pitch
to a woman's, and 164 to 175 Hz within one (2026-12-29). Its audio is sent as it is made, cut at the
voice's rests (`gemini_speech_gateway.SaidPieces`), the first piece about 0.6 s after the ask.

## The call's transcriber

Off by default (owner, 2026-12-18): `ready` carries `live_listen: false`, the phone opens no
WebRTC mic, and each utterance is a clip (`early`, or `audio_base64`), read on OpenRouter by
Whisper Large v3 Turbo first in English, Spanish, French, Portuguese, Russian and Turkish
(fastest and cheapest), then Gemini 3.5 Transcribe; by Gemini 3.5 Transcribe first in every
other language, Amharic and Hindi included, which Whisper writes wrong; then the language's
recorded-clip routes (`speech.service.live_talk_routes`). Whisper names the language it heard,
and a clip in one outside its six goes on to Gemini, so Amharic said with the app in English
is still written in Ethiopic (`transcription_gateway.transcribe_via_openrouter`, `heard_in`). Once Amharic is in the chat (one
of its last 8 lines as the call opens, or a turn of the call: `LiveCall.note`), the rest of the call
goes to Gemini first, told `language: am`, whatever the app's language: on 2026-12-29 Whisper wrote
an Amharic call as English ("But I'm going to sit down"), and Gemini left to find the language wrote
1 of 8 short Amharic sentences right, told it 8 of 8, English still as English. No other language is
told: Arabic, Hindi and Swahili told `am` came back in Ethiopic. Told `am`, short English came
back in Ethiopic too ("Not much" as "ኖት ማች"), so in such a call each clip is also read by Whisper
and by Gemini told nothing: two or more words both write the same, which Whisper calls English, are
the clip's (`modules/speech/english_said.py`; 11 of 12 short English lines, 1 of 20 Amharic wrongly). The streamed session below cost $0.017 a minute of call,
silence included, and wrote Portuguese and Amharic wrong; a clip bills only the speech and
reads all seven app languages, about a second slower to the reply. With the session off, iOS
interrupts by tap, as Android does.

With `LIVE_TALK_LIVE_TRANSCRIPTION_ENABLED` on: one OpenAI transcription session (`gpt-live-transcribe`, the dictation model) for the whole
call, opened like live dictation's (`modules/speech/live_listen.py`): the phone makes a WebRTC
offer and sends it up the socket (`listen_offer`); the server mints the session's short-lived
secret, which it keeps, opens the call with the offer and sends OpenAI's answer back
(`listen_answer`). No OpenAI key or secret reaches the phone. The mic's audio then flows from
the phone to OpenAI over WebRTC, through the phone's echo canceller, and the words come back on
the call's data channel. gpt-live-transcribe takes no server VAD (`turn_detection` must be
null): the phone's VAD ends each turn and commits it (`input_audio_buffer.commit`), and a fresh
turn clears what the session holds (`input_audio_buffer.clear`), Raylem's own voice included.

The server hangs the session up when the call's socket closes, and the `dictation_hangup` job
hangs it up after an hour and 30 s whatever the phone does (by wall time: the call's pauses
cost no minutes, so the minutes left would cut it off early). It takes none of the day's voice inputs. Its cost, about $0.017 a
minute of call, is logged per call (`live_talk_listen seconds= usd=`) and counted toward the
voice spend; switch: `LIVE_TALK_LIVE_TRANSCRIPTION_ENABLED` (off).

## Socket protocol

Endpoint: `GET /ws/live-talk/{chat_id}` (WebSocket, `modules/speech/live_socket.py`). Every
frame is JSON text.

### Phone → server

| Frame | Fields | Meaning |
|---|---|---|
| `auth` (first, within `WS_AUTH_TIMEOUT_SECONDS`) | `token`, `client_timezone`, `language` (app locale), `model` (the alias a typed send would use; null = Auto) | Opens the call; answered `ready` or `error`. The token's expiry is checked here; each later turn checks only that no sign-out or deletion revoked it, so a call outlives its token's hour. The phone refreshes an hour-old token before it connects |
| `listen_offer` | `sdp` | The phone's WebRTC offer for the call's transcriber; answered `listen_answer` or `listen_failed`. One a call |
| `early` | `id` (1-64 chars), `sample_rate`, `audio_base64` (16-bit mono PCM: the sound since the last one with this `id`), `more` (true: speech still going, a 10 s part, only kept), `show` (true, with `more`: sent about every 0.7 s of speech while the chat shows; its words come back as `words` and answer no turn) | What the user has said by a pause, transcribed at once (`modules/speech/live_early.py`); more speech sends more, and the whole is transcribed again |
| `turn` | `turn_id` (1-64 chars), `text` (the transcriber's words; only once it is open), `early` (the utterance sent as it was said) + `lead_ms`, or `audio_base64` + `filename` + `lead_ms` (a recorded clip, and how long it ran before the speech began), `speech_ms`, `ended_ms_ago` (VAD end of speech to send) | One utterance. A `turn` while a reply plays is a barge-in: the old turn is interrupted first, and the new one waits for it to save |
| `interrupt` | | Stop the reply's voice now and the reply itself |
| `heard` | `turn_id`, `first_audio_ms` | The phone's end of speech to first audio played, logged as `live_talk_heard`; it also sets when an interrupted reply's voice starts counting toward the month's minutes (at most 4 s after the first clip was sent) |
| `end` | | Hang up: a turn still saving gets its `turn_end`, then a final `status`, then the server closes the socket. The phone keeps it open until that `status` (at most 45 s), so the turn's saved rows replace its lines |

### Server → phone

| Frame | Fields | Meaning |
|---|---|---|
| `ready` | `remaining_seconds`, `limit_seconds` | The call may start |
| `listen_answer` | `sdp` | OpenAI's answer: the call's transcriber is open |
| `listen_failed` | | No transcriber: the phone sends each turn's sound itself |
| `words` | `id` (the `early` frame's), `text` | What the user has said so far, at each pause and, while the chat shows, as they speak; none once the turn is sent |
| `transcript` | `turn_id`, `text` | What the user said |
| `no_speech` | `turn_id` | The clip held no words; nothing else follows for it |
| `audio` | `turn_id`, `seq`, `audio_base64`, `content_type` (`audio/mpeg` or `audio/wav`), `levels` (the clip's loudness, 0 to 100, one for each 50 ms: the face moves with it, `voice_levels.py`), `text` | One spoken sentence, in `seq` order |
| `turn_end` | `turn_id`, `interrupted`, `user_message`, `assistant_message` (saved rows; with no reply saved, the user's row only when this turn saved it), `remaining_seconds` (0 when the reply stopped at the month's minutes), `voice_cut_short` (a clip could not be made, so the voice stopped there and the phone says the rest is in the chat) | After the turn's last clip |
| `status` | `remaining_seconds`, `limit_seconds` | After `end` |
| `error` | `turn_id`, `code`, `message`, `ends_call` | A refusal; `ends_call` closes the call (`not_in_plan`, `consent_required`, `live_talk_minutes_used`, the spend caps, `quota_exceeded`, `not_found`, `unavailable`); others (`transcription_failed`, `failed`, `invalid_frame`, `speech_rate_limited`) end only the turn |

## Timing

Each turn logs `live_talk_turn`: `stt` (`live`, the call's transcriber, `early`, transcribed from the user's pause, or `clip`),
`speech_to_transcript_ms` (the phone's VAD wait included; for a text turn, the phone's commit
and wait for the final words plus the send),
`transcript_to_first_token_ms`, `first_token_to_first_sentence_ms`,
`first_sentence_to_first_audio_ms`, `speech_to_first_audio_sent_ms`, and the speech, reply audio,
STT and TTS cost; the phone's `heard` follows as `live_talk_heard`.

Measured 2026-12-15, branch API on a laptop, 12 English turns and 4 Amharic, Pro on Auto
(medians, ms): end of speech to first audio sent **3,876** in English (the VAD's 700
included; transcript 766, first token 1,581, first sentence to first audio 504) and about
**4,800** in Amharic. The chat turn's first token is most of it, and varies most (436 to
4,495 ms, by the model Auto picks); the 2 s target needs a faster first token than the chat
turn gives today.

Measured 2026-12-29 the same way, 5 turns each (medians, ms), a clip sent after 700 ms of quiet
against words sent at the first pause and a turn after 550: end of speech to transcript 1,812 to
606 in English and 1,319 to 856 in Amharic; to first audio sent 3,074 to **1,763** and 3,593 to
**3,011**.
