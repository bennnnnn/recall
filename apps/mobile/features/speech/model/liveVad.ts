/**
 * Live talk's ear: when the user started and stopped speaking, read from the recorder's level
 * (`lib/speech/voiceAudio.ts`, a reading every 60 ms on the waveform's 0 to 1 scale). Pure, so
 * each rule is tested on readings alone.
 *
 * Speech starts once the level stays over the threshold for `SPEECH_START_READINGS` readings in
 * a row (a cough or a tap on the table is one). The turn ends after `END_SILENCE_MS` of quiet
 * after speech, when the user taps, or when its speech runs `MAX_TURN_MS`. A listen that hears no
 * speech for `QUIET_RESTART_MS` starts its recording over, so a long silence never grows a file.
 */

/** How often the recorder reports a level (`startVoiceRecording`'s meter tick). */
const READING_MS = 60;
/** A reading at or over this is speech while listening. */
const SPEECH_LEVEL = 0.35;
/**
 * Over Raylem's own voice (the call's echo-cancelled mic, `hearsOverReply`): louder and longer,
 * so what is left of the reply in the mic is never taken for the user.
 */
const BARGE_IN_LEVEL = 0.6;
/** Readings in a row over the level before it counts as speech (about 120 ms). */
export const SPEECH_START_READINGS = 2;
/** Readings in a row over the barge-in level (about 180 ms). */
const BARGE_IN_READINGS = 3;
/** Quiet after speech that ends the turn: the one tunable that trades speed for patience. */
const END_SILENCE_MS = 550;
/**
 * The longest a turn's speech runs, from when it began: a user who thought for half a minute
 * first used to get 15 s to speak (voice review, 2026-12-21). Before speech the restarts keep a
 * recording's lead under `NOISY_RESTART_MS`, so one holds at most 40 s of lead and 45 s of speech
 * (about 1.4 MB at the recorder's 128 kbit/s, ~1.9 MB as base64 in one socket frame: under the
 * server's 2 MiB `--ws-max-size`, which `liveVad.test.ts` holds it to).
 */
const MAX_TURN_MS = 45_000;
/** A listen with no speech this long starts its recording over, once it is quiet. */
const QUIET_RESTART_MS = 20_000;
/**
 * Any sound at all, speech or not: a restart waits for `RESTART_QUIET_MS` without one. On the
 * S23 a sentence that began under the speech level was cut by the restart, and only its last
 * words were sent ("And show the steps please.", 2026-12-18).
 */
export const SOUND_LEVEL = 0.22;
const RESTART_QUIET_MS = 1_500;
/** A room never quiet still starts over here: the most lead a recording carries. */
const NOISY_RESTART_MS = 40_000;

export type VadState = {
  /** When this recording started. */
  startedAt: number;
  /** Readings in a row over the level. */
  loudRun: number;
  /** When the speech began (the first loud reading of the run that started it); null before. */
  speechAt: number | null;
  /** The last loud reading once speech began: where the user stopped. */
  lastVoiceAt: number | null;
  /** The last reading with any sound (`SOUND_LEVEL`), before speech: a restart waits for quiet. */
  lastSoundAt?: number;
};

export type VadSettings = { level: number; readings: number };

/**
 * Whether the call's transcriber ear listens while Raylem's voice plays, so the user can cut it
 * off by speaking. Not on Android (owner, 2026-12-18): Raylem's voice plays through expo-audio,
 * which the call's WebRTC echo canceller does not hear, so on the S23 the mic took Raylem's own
 * words for the user's and the call answered itself turn after turn. There a tap on the face
 * interrupts, as it does for the recorded-clip ear (`liveEar.ts`) on every phone.
 */
export function hearsOverReply(os: string): boolean {
  return os !== "android";
}

export const LISTENING: VadSettings = { level: SPEECH_LEVEL, readings: SPEECH_START_READINGS };
export const OVER_PLAYBACK: VadSettings = { level: BARGE_IN_LEVEL, readings: BARGE_IN_READINGS };

/** What a reading or a tap means for the turn. */
export type VadOutcome =
  | { type: "none" }
  | { type: "speech_started" }
  /**
   * The user finished: `endedAt` is when they stopped, `speechMs` how long they spoke, `leadMs`
   * how long the recording ran before they began (no speech to charge for).
   */
  | { type: "turn_ended"; endedAt: number; speechMs: number; leadMs: number }
  /** Nothing worth sending was heard: drop the recording and listen again. */
  | { type: "no_speech" };

export function startVad(at: number): VadState {
  return { startedAt: at, loudRun: 0, speechAt: null, lastVoiceAt: null };
}

function ended(state: VadState, endedAt: number): VadOutcome {
  if (state.speechAt == null) return { type: "no_speech" };
  return {
    type: "turn_ended", endedAt, speechMs: Math.max(1, endedAt - state.speechAt), leadMs: Math.max(0, state.speechAt - state.startedAt),
  };
}

/** One level reading at `at`. */
export function vadLevel(
  state: VadState,
  level: number,
  at: number,
  settings: VadSettings = LISTENING,
): { state: VadState; outcome: VadOutcome } {
  const loud = level >= settings.level;
  const loudRun = loud ? state.loudRun + 1 : 0;
  let next: VadState = { ...state, loudRun, ...(level >= SOUND_LEVEL ? { lastSoundAt: at } : {}) };
  if (state.speechAt == null) {
    if (loudRun >= settings.readings) {
      // The run's first reading is where the speech began.
      next = { ...next, speechAt: at - (loudRun - 1) * READING_MS, lastVoiceAt: at };
      return { state: next, outcome: { type: "speech_started" } };
    }
    const listened = at - state.startedAt;
    const quiet = at - (next.lastSoundAt ?? state.startedAt) >= RESTART_QUIET_MS;
    if ((listened >= QUIET_RESTART_MS && quiet) || listened >= NOISY_RESTART_MS) {
      return { state: next, outcome: { type: "no_speech" } };
    }
    return { state: next, outcome: { type: "none" } };
  }
  if (loud) next = { ...next, lastVoiceAt: at };
  const lastVoiceAt = next.lastVoiceAt ?? at;
  if (at - state.speechAt >= MAX_TURN_MS) return { state: next, outcome: ended(next, lastVoiceAt) };
  if (at - lastVoiceAt >= END_SILENCE_MS) return { state: next, outcome: ended(next, lastVoiceAt) };
  return { state: next, outcome: { type: "none" } };
}

/** The user tapped to say they are done: the turn ends now, or holds nothing worth sending. */
export function vadTap(state: VadState, at: number): VadOutcome {
  return ended(state, at);
}

/** What one reading means for an ear: a barge-in, a fresh start over Raylem's voice, or the VAD's outcome. */
type EarReading = { vad: VadState } & (
  | { type: "barge_in" }
  | { type: "restart" }
  | { type: "outcome"; outcome: VadOutcome }
);

/**
 * One level reading for an ear listening in `settings`. Over Raylem's voice (`OVER_PLAYBACK`)
 * speech starting is a barge-in, and a long quiet is no utterance: the ear starts over.
 */
function readEarLevel(vad: VadState, settings: VadSettings, level: number, at: number): EarReading {
  const step = vadLevel(vad, level, at, settings);
  const over = settings === OVER_PLAYBACK;
  if (over && step.outcome.type === "speech_started") return { vad: step.state, type: "barge_in" };
  if (over && step.outcome.type === "no_speech") return { vad: startVad(at), type: "restart" };
  return { vad: step.state, type: "outcome", outcome: step.outcome };
}

/** An ear's take: its VAD, the settings it listens with, and whether it has ended. */
type EarTake = { vad: VadState; settings: VadSettings; done: boolean };

/** What an ear does with a reading (`readEarLevel`). */
type EarActs = { bargeIn: () => void; restart: () => void; finish: (outcome: VadOutcome) => void };

/** One reading for an ear's take, while it is the take now listening (`live`). */
export function onEarLevel(take: EarTake, live: boolean, level: number, at: number, acts: EarActs): void {
  if (take.done || !live) return;
  const reading = readEarLevel(take.vad, take.settings, level, at);
  take.vad = reading.vad;
  if (reading.type === "barge_in") acts.bargeIn();
  else if (reading.type === "restart") acts.restart();
  else acts.finish(reading.outcome);
}
