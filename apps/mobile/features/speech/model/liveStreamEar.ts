/**
 * Live talk's streaming ear: the microphone's sound is read as it comes (`micStream.ts`), so what
 * the user said goes up at each short pause (`onPause`), while the VAD (`liveVad.ts`) still waits to
 * see whether they are done. The server has it transcribed by the time the turn is sent, which then
 * carries no clip. Where the phone cannot stream its microphone the recorded-clip ear takes over
 * (`liveEar.ts`, `onFailed`). Like that ear, it never listens while Raylem speaks.
 */
import type { EarHandlers, LiveEar } from "@/features/speech/model/liveEar";
import { LISTENING, onEarLevel, startVad, vadTap, type VadOutcome, type VadState } from "@/features/speech/model/liveVad";
import { pcm16AtRate, pcm16Base64, pcm16Db } from "@/lib/audio/pcm";
import { reportFailure } from "@/lib/sentry";
import { startMicStream, type MicStream } from "@/lib/speech/micStream";
import { meteringLevel, platformMeterKind } from "@/lib/speech/voiceAudio";

/** Quiet after speech before what was said so far goes up; the turn itself ends later. */
const PAUSE_MS = 250;
/** The sound kept from before the speech began, so its first syllable is whole. */
const LEAD_MS = 600;
/** The VAD reads a level this often; the microphone's buffers are cut to it. */
const READING_MS = 50;
/** What goes up: some Androids can only record at 48 kHz, three times the bytes. */
const SEND_RATE = 16_000;
/**
 * Speech with no pause goes up in parts this long. With the most lead a take holds (40 s), a
 * frame is 1.8 MB: under the server's 2 MiB `--ws-max-size`.
 */
const PART_MS = 10_000;

export type EarlySpeech = { id: string; sampleRate: number; audioBase64: string; more?: boolean };

type StreamEarHandlers = EarHandlers & {
  /** What the user said since the last pause: the utterance `id`'s next sound. */
  onPause: (speech: EarlySpeech) => void;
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
  /** The last sound of any loudness already sent: soft words after a pause still go up. */
  sentSoundAt: number | null;
};

function newTake(id: string, at: number): Take {
  return {
    id, mic: null, vad: startVad(at), settings: LISTENING, done: false,
    sampleRate: 0, unsent: [], unsentMs: 0, leadMs: null, sentVoiceAt: null, sentSoundAt: null,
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

/** The sound not sent yet, now sent; null when there is none. */
function takeUnsent(take: Take, more: boolean): EarlySpeech | null {
  if (!more) {
    take.sentVoiceAt = take.vad.lastVoiceAt;
    take.sentSoundAt = take.vad.lastSoundAt ?? null;
  }
  if (take.unsent.length === 0) return null;
  const speech = { id: take.id, sampleRate: take.sampleRate, audioBase64: pcm16Base64(take.unsent), ...(more ? { more } : {}) };
  take.unsent = [];
  take.unsentMs = 0;
  return speech;
}

/** The sound cut to the VAD's readings, each with when it ended. */
function* readings(samples: Int16Array, sampleRate: number, now: number): Generator<{ sound: Int16Array; at: number }> {
  const size = Math.max(1, Math.round((sampleRate * READING_MS) / 1000));
  for (let from = 0; from < samples.length; from += size) {
    const sound = samples.slice(from, from + size);
    yield { sound, at: now - ((samples.length - from - sound.length) / sampleRate) * 1000 };
  }
}

export function createStreamEar(handlers: StreamEarHandlers, now: () => number = Date.now): LiveEar {
  let take: Take | null = null;
  let generation = 0;
  /** The last microphone letting go: the next one opens after it, never under it. */
  let closing: Promise<void> = Promise.resolve();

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
    if (outcome.type === "turn_ended") {
      if (current.sentSoundAt !== current.vad.lastSoundAt) sendUnsent(current);
      handlers.onUtterance({ early: current.id, leadMs: current.leadMs ?? 0 }, outcome.endedAt, outcome.speechMs);
      void close(current);
      return;
    }
    void close(current).then(() => handlers.onNoSpeech());
  };

  /** `more`: a part of speech still going, transcribed only at its pause. */
  const sendUnsent = (current: Take, more = false) => {
    const speech = takeUnsent(current, more);
    if (speech) handlers.onPause(speech);
  };

  const onReading = (current: Take, sound: Int16Array, at: number) => {
    current.unsent.push(sound);
    current.unsentMs += (sound.length / current.sampleRate) * 1000;
    onEarLevel(current, take === current, meteringLevel(pcm16Db(sound, platformMeterKind())), at, {
      bargeIn: handlers.onBargeIn,
      restart: () => undefined,
      finish: (outcome) => finish(current, outcome),
    });
    const { speechAt, lastVoiceAt } = current.vad;
    if (speechAt == null) keepLead(current, at);
    else current.leadMs ??= Math.max(0, current.unsentMs - (at - speechAt));
    const paused = lastVoiceAt != null && at - lastVoiceAt >= PAUSE_MS && current.sentVoiceAt !== lastVoiceAt;
    if (current.done) return;
    if (paused) sendUnsent(current);
    else if (speechAt != null && current.unsentMs >= PART_MS) sendUnsent(current, true);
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
            void close(current);
            // Not one sound: this way of listening is what failed, so the recorded clip takes over.
            const error = new Error("microphone_stopped");
            if (heard) handlers.onError(error);
            else handlers.onFailed(error);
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
    endNow: () => {
      if (take) finish(take, vadTap(take.vad, now()));
    },
    stop,
    close: stop,
  };
}
