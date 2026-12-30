/**
 * Live talk's streaming ear: the microphone's sound is read as it comes (`micStream.ts`), so what
 * the user said goes up at each short pause (`onPause`), while the VAD (`liveVad.ts`) still waits to
 * see whether they are done. The server has it transcribed by the time the turn is sent, which then
 * carries no clip. Where the phone cannot stream its microphone the recorded-clip ear takes over
 * (`liveEar.ts`, `onFailed`). Like that ear, it never listens while Raylem speaks.
 */
import type { EarHandlers, LiveEar } from "@/features/speech/model/liveEar";
import {
  LISTENING, onEarLevel, SOUND_LEVEL, SPEECH_START_READINGS, startVad, type VadOutcome, type VadState,
} from "@/features/speech/model/liveVad";
import { pcm16AtRate, pcm16Base64, pcm16Db } from "@/lib/audio/pcm";
import { reportFailure } from "@/lib/sentry";
import { startMicStream, type MicStream } from "@/lib/speech/micStream";
import { meteringLevel, platformMeterKind } from "@/lib/speech/voiceAudio";

/** Quiet after speech before what was said so far goes up; the turn itself ends later. */
const PAUSE_MS = 250;
/** The sound kept from before the speech began, so its first syllable is whole. */
const LEAD_MS = 600;
/** Digital silence, as a microphone gives while it opens: not the room. */
const NO_SOUND_DB = -160;
/** How far over the room's noise a soft word is in decibels: a fan alone is none. */
const OVER_ROOM_DB = 6;
/** The VAD reads a level this often; the microphone's buffers are cut to it. */
const READING_MS = 50;
/** What goes up: some Androids can only record at 48 kHz, three times the bytes. */
const SEND_RATE = 16_000;
/**
 * Speech with no pause goes up in parts this long. With the most lead a take holds (40 s), a
 * frame is 1.8 MB: under the server's 2 MiB `--ws-max-size`.
 */
const PART_MS = 10_000;
/** While the chat shows, speech goes up this often, so its words are written as it is said. */
const SHOW_MS = 700;

export type EarlySpeech = { id: string; sampleRate: number; audioBase64: string; more?: boolean; show?: boolean };

type StreamEarHandlers = EarHandlers & {
  /** What the user said since the last pause: the utterance `id`'s next sound. */
  onPause: (speech: EarlySpeech) => void;
  /** The chat shows, so the words are wanted while they are said. */
  wordsShown?: () => boolean;
  /** This phone cannot stream its microphone. */
  onFailed: (error: unknown) => void;
};

type Take = {
  id: string;
  mic: MicStream | null;
  vad: VadState;
  settings: typeof LISTENING;
  done: boolean;
  sampleRate: number;
  /** The sound not sent yet, and how long it runs. */
  unsent: Int16Array[];
  unsentMs: number;
  /** The sound kept from before the speech, once it began. */
  leadMs: number | null;
  /** The last voice already sent: a pause sends once, and again only after more speech. */
  sentVoiceAt: number | null;
  /** The quietest reading so far, in decibels: how loud the room is without the user. */
  roomDb: number | null;
  /** After a pause was sent: readings in a row over the room's noise, words too soft to count as
   * speech; `softWords` once there were enough to send again. */
  softRun: number;
  softWords: boolean;
  /** When the last sound went up. */
  sentAt: number;
};

function newTake(id: string, at: number): Take {
  return {
    id, mic: null, vad: startVad(at), settings: LISTENING, done: false,
    sampleRate: 0, unsent: [], unsentMs: 0, leadMs: null, sentVoiceAt: null,
    roomDb: null, softRun: 0, softWords: false, sentAt: 0,
  };
}

/**
 * Before any speech, only the newest `LEAD_MS` is kept, and all of any sound still going: a
 * sentence that begins softly is under the speech level until it grows louder.
 */
function keepLead(take: Take, at: number): void {
  if (at - (take.vad.lastSoundAt ?? 0) < LEAD_MS) return;
  while (take.unsent.length > 1) {
    const first = ((take.unsent[0]?.length ?? 0) / take.sampleRate) * 1000;
    if (take.unsentMs - first < LEAD_MS) return;
    take.unsent.shift();
    take.unsentMs -= first;
  }
}

/** The words before a `pause`, a `part` of a long run, or a part whose words are to be `shown` now. */
type Due = "pause" | "part" | "shown";

/** The sound not sent yet, now sent; null when there is none. */
function takeUnsent(take: Take, due: Due): EarlySpeech | null {
  const more = due !== "pause";
  if (!more) {
    take.sentVoiceAt = take.vad.lastVoiceAt;
    take.softRun = 0;
    take.softWords = false;
  }
  if (take.unsent.length === 0) return null;
  const speech = { id: take.id, sampleRate: take.sampleRate, audioBase64: pcm16Base64(take.unsent), ...(more ? { more } : {}), ...(due === "shown" ? { show: true } : {}) };
  take.unsent = [];
  take.unsentMs = 0;
  return speech;
}

/** Words too soft to count as speech, after a pause was sent: sound over the room's own noise. */
function hearSoftWords(take: Take, db: number, level: number): void {
  if (db > NO_SOUND_DB) take.roomDb = Math.min(take.roomDb ?? db, db);
  if (take.sentVoiceAt == null) return;
  const soft = level >= SOUND_LEVEL && db >= (take.roomDb ?? NO_SOUND_DB) + OVER_ROOM_DB;
  take.softRun = soft ? take.softRun + 1 : 0;
  if (take.softRun >= SPEECH_START_READINGS) take.softWords = true;
}

/** What goes up after a reading, if anything. */
function dueNow(take: Take, at: number, wordsShown: boolean): Due | null {
  const { speechAt, lastVoiceAt } = take.vad;
  if (speechAt == null) {
    keepLead(take, at);
    return null;
  }
  take.leadMs ??= Math.max(0, take.unsentMs - (at - speechAt));
  const newWords = lastVoiceAt != null && take.sentVoiceAt !== lastVoiceAt;
  if (newWords && at - lastVoiceAt >= PAUSE_MS) return "pause";
  if (lastVoiceAt === at && wordsShown && at - Math.max(speechAt, take.sentAt) >= SHOW_MS) return "shown";
  return take.unsentMs >= PART_MS ? "part" : null;
}

/** The sound cut to the VAD's readings, each with when it ended. */
function* readings(samples: Int16Array, sampleRate: number, now: number): Generator<{ sound: Int16Array; at: number }> {
  const size = Math.max(1, Math.round((sampleRate * READING_MS) / 1000));
  for (let from = 0; from < samples.length; from += size) {
    const sound = samples.slice(from, from + size);
    yield { sound, at: now - ((samples.length - from - sound.length) / sampleRate) * 1000 };
  }
}

/** What a microphone that stopped by itself means for the call; `sinceTurn` once a turn was heard. */
function stoppedMic(handlers: StreamEarHandlers) {
  let before = false;
  return {
    sinceTurn: () => { before = false; },
    stopped: (heard: boolean, listenAgain: () => void) => {
      const again = before;
      before = heard;
      // Not one sound: this way of listening is what failed, so the recorded clip takes over.
      if (!heard) handlers.onFailed(new Error("microphone_stopped"));
      // Twice in a row: the microphone is gone.
      else if (again) handlers.onError(new Error("microphone_stopped"));
      // A headset came or went: iOS stops the stream under it, and a new one hears.
      else listenAgain();
    },
  };
}

export function createStreamEar(handlers: StreamEarHandlers, now: () => number = Date.now): LiveEar {
  let take: Take | null = null;
  let generation = 0;
  /** The last microphone letting go: the next one opens after it, never under it. */
  let closing: Promise<void> = Promise.resolve();
  const micEnd = stoppedMic(handlers);

  const close = (current: Take): Promise<void> => {
    current.done = true;
    current.unsent = [];
    const { mic } = current;
    current.mic = null;
    if (mic) closing = mic.stop().catch((error: unknown) => reportFailure("live_talk", error));
    return closing;
  };

  const finish = (current: Take, outcome: VadOutcome) => {
    if (current.done || (outcome.type !== "no_speech" && outcome.type !== "turn_ended")) return;
    if (take === current) take = null;
    micEnd.sinceTurn();
    if (outcome.type === "turn_ended") {
      if (current.softWords || current.sentVoiceAt !== current.vad.lastVoiceAt) sendUnsent(current);
      handlers.onUtterance({ early: current.id, leadMs: current.leadMs ?? 0 }, outcome.endedAt, outcome.speechMs);
      void close(current);
      return;
    }
    void close(current).then(() => handlers.onNoSpeech());
  };

  const sendUnsent = (current: Take, due: Due = "pause") => {
    current.sentAt = now();
    const speech = takeUnsent(current, due);
    if (speech) handlers.onPause(speech);
  };

  const onReading = (current: Take, sound: Int16Array, at: number) => {
    current.unsent.push(sound);
    current.unsentMs += (sound.length / current.sampleRate) * 1000;
    const db = pcm16Db(sound, platformMeterKind());
    const level = meteringLevel(db);
    hearSoftWords(current, db, level);
    onEarLevel(current, take === current, level, at, {
      bargeIn: handlers.onBargeIn,
      restart: () => undefined,
      finish: (outcome) => finish(current, outcome),
    });
    const due = dueNow(current, at, handlers.wordsShown?.() ?? false);
    if (due && !current.done) sendUnsent(current, due);
  };

  const onSamples = (current: Take, samples: Int16Array, sampleRate: number) => {
    current.sampleRate = Math.min(sampleRate, SEND_RATE);
    for (const { sound, at } of readings(samples, sampleRate, now())) {
      if (take === current) onReading(current, pcm16AtRate(sound, sampleRate, SEND_RATE), at);
    }
  };

  const stop = async () => {
    generation += 1;
    const current = take;
    take = null;
    await (current ? close(current) : closing);
  };

  return {
    hearsOverPlayback: false,
    listen: async () => {
      await stop();
      const mine = generation;
      const current = newTake(`${now()}-${mine}`, now());
      take = current;
      try {
        const mic = await startMicStream({
          onSamples: (samples, rate) => onSamples(current, samples, rate),
          onEnded: (heard) => {
            if (take !== current || current.done) return;
            take = null;
            const closed = close(current);
            micEnd.stopped(heard, () => void closed.then(() => mine === generation && handlers.onNoSpeech()));
          },
        });
        current.mic = mic;
        // Stopped, or ended, while the microphone opened: let it go.
        if (mine !== generation || current.done) await close(current);
      } catch (error) {
        if (take === current) take = null;
        if (mine === generation) handlers.onFailed(error);
      }
    },
    keep: () => undefined,
    stop,
    close: stop,
  };
}
