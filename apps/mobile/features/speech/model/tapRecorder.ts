import { reportFailure } from "@/lib/sentry";
import type { VoiceRecorder } from "@/lib/speech/voiceAudio";
import type { PreRoll } from "@/features/speech/model/liveTake";
import { sleep } from "@/lib/scheduleTimeout";

/** A level at or over this is speech (the waveform's 0 to 1 scale). */
const SPEECH_LEVEL = 0.28;
/** A recording with fewer speech readings than this heard nothing worth sending. */
const MIN_SPEECH_SAMPLES = 2;
const METER_REST = 0.12;

/** The composer mic's recorder from the tap (`useVoiceInput`), and what the live take asks of it. */
type TapRecorder = {
  /** The recorder is the composer's: its level drives the wave and counts speech. */
  attach: (next: VoiceRecorder, setLevel: (level: number) => void) => void;
  /** The recorder leaves the composer: no more level, no more speech counted. */
  detach: () => VoiceRecorder | null;
  active: () => VoiceRecorder | null;
  heardSpeech: () => boolean;
  /** What the recorder hears now: `quiet` when no speech (a seam there splits no word). */
  meter: () => { quiet: boolean; db: number | undefined };
  /**
   * The live call has the mic: the recorder leaves the composer now and stops `afterMs`
   * later, leaving the audio session in record mode (the call is capturing).
   */
  handOff: (afterMs: number) => PreRoll;
};

export function createTapRecorder(): TapRecorder {
  let recorder: VoiceRecorder | null = null;
  let unsubscribe: (() => void) | null = null;
  let last: { level: number; db: number | undefined } = { level: METER_REST, db: undefined };
  let speechSamples = 0;
  const detach = () => {
    const active = recorder;
    recorder = null;
    unsubscribe?.();
    unsubscribe = null;
    return active;
  };
  const heardSpeech = () => speechSamples >= MIN_SPEECH_SAMPLES;
  return {
    attach: (next, setLevel) => {
      speechSamples = 0;
      last = { level: METER_REST, db: undefined };
      recorder = next;
      unsubscribe?.();
      unsubscribe = next.subscribeMetering((level, db) => {
        setLevel(level);
        last = { level, db };
        if (level >= SPEECH_LEVEL) speechSamples += 1;
      });
    },
    detach,
    active: () => recorder,
    heardSpeech,
    meter: () => ({ quiet: last.level < SPEECH_LEVEL, db: last.db }),
    handOff: (afterMs) => {
      const heard = heardSpeech();
      const active = detach();
      if (!active) return { heardSpeech: false, file: Promise.resolve(null) };
      const file = sleep(afterMs)
        .then(() => active.stop({ keepAudioMode: true }))
        .catch((error: unknown) => {
          reportFailure("live_dictation", error);
          return null;
        });
      return { heardSpeech: heard, file };
    },
  };
}
