/**
 * Live talk's streaming ear: the microphone's sound is read as it comes (`micStream.ts`), so what
 * the user said goes up at each short pause (`onPause`), while the VAD (`liveVad.ts`) still waits to
 * see whether they are done. The server has it transcribed by the time the turn is sent, which then
 * carries no clip. Where the phone cannot stream its microphone the recorded-clip ear takes over
 * (`liveEar.ts`, `onFailed`). Like that ear, it never listens while Raylem speaks.
 */
import type { EarHandlers, LiveEar } from "@/features/speech/model/liveEar";
import { LISTENING, onEarLevel, startVad, vadTap, type VadOutcome, type VadState } from "@/features/speech/model/liveVad";
import { pcm16Base64, pcm16Db } from "@/lib/audio/pcm";
import { reportFailure } from "@/lib/sentry";
import { startMicStream, type MicStream } from "@/lib/speech/micStream";
import { meteringLevel, platformMeterKind } from "@/lib/speech/voiceAudio";

/** Quiet after speech before what was said so far goes up; the turn itself ends later. */
const PAUSE_MS = 250;
/** The sound kept from before the speech began, so its first syllable is whole. */
const LEAD_MS = 600;
/** The VAD reads a level this often; the microphone's buffers are cut to it. */
const READING_MS = 50;

export type EarlySpeech = { id: string; sampleRate: number; audioBase64: string };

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
};

let takes = 0;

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

  const sendUnsent = (current: Take) => {
    current.sentVoiceAt = current.vad.lastVoiceAt;
    if (current.unsent.length === 0) return;
    handlers.onPause({ id: current.id, sampleRate: current.sampleRate, audioBase64: pcm16Base64(current.unsent) });
    current.unsent = [];
    current.unsentMs = 0;
  };

  const finish = (current: Take, outcome: VadOutcome) => {
    if (current.done || (outcome.type !== "no_speech" && outcome.type !== "turn_ended")) return;
    if (take === current) take = null;
    if (outcome.type === "turn_ended") {
      if (current.sentVoiceAt !== current.vad.lastVoiceAt) sendUnsent(current);
      handlers.onUtterance({ early: current.id, leadMs: current.leadMs ?? 0 }, outcome.endedAt, outcome.speechMs);
      void close(current);
      return;
    }
    void close(current).then(() => handlers.onNoSpeech());
  };

  const keepLead = (current: Take) => {
    while (current.unsent.length > 1) {
      const first = ((current.unsent[0]?.length ?? 0) / current.sampleRate) * 1000;
      if (current.unsentMs - first < LEAD_MS) return;
      current.unsent.shift();
      current.unsentMs -= first;
    }
  };

  const onSamples = (current: Take, samples: Int16Array, sampleRate: number) => {
    if (current.done || take !== current) return;
    current.sampleRate = sampleRate;
    const size = Math.max(1, Math.round((sampleRate * READING_MS) / 1000));
    const heardAt = now() - (samples.length / sampleRate) * 1000;
    for (let from = 0; from < samples.length && !current.done; from += size) {
      const reading = samples.slice(from, from + size);
      const at = heardAt + ((from + reading.length) / sampleRate) * 1000;
      current.unsent.push(reading);
      current.unsentMs += (reading.length / sampleRate) * 1000;
      const level = meteringLevel(pcm16Db(reading, platformMeterKind()));
      onEarLevel(current, take === current, level, at, {
        bargeIn: handlers.onBargeIn,
        restart: () => undefined,
        finish: (outcome) => finish(current, outcome),
      });
      const { speechAt, lastVoiceAt } = current.vad;
      if (speechAt == null) keepLead(current);
      else current.leadMs ??= Math.max(0, current.unsentMs - (at - speechAt));
      const paused = lastVoiceAt != null && at - lastVoiceAt >= PAUSE_MS && current.sentVoiceAt !== lastVoiceAt;
      if (paused && !current.done) sendUnsent(current);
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
      takes += 1;
      const current: Take = {
        id: `${now()}-${takes}`, mic: null, vad: startVad(now()), settings: LISTENING, done: false,
        sampleRate: 0, unsent: [], unsentMs: 0, leadMs: null, sentVoiceAt: null,
      };
      take = current;
      try {
        const mic = await startMicStream({
          onSamples: (samples, rate) => onSamples(current, samples, rate),
          onEnded: () => {
            if (take !== current || current.done) return;
            take = null;
            void close(current);
            handlers.onError(new Error("microphone_stopped"));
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
