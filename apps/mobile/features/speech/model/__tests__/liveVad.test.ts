import {
  hearsOverReply,
  LISTENING,
  OVER_PLAYBACK,
  startVad,
  vadLevel,
  vadCutOff,
  type VadOutcome,
  type VadSettings,
  type VadState,
} from "@/features/speech/model/liveVad";

// The VAD's tunables, as liveVad.ts sets them: the recorder's meter tick, the quiet that ends a
// turn, the longest turn, and the silence after which a listen starts over.
const READING_MS = 60;
const END_SILENCE_MS = 550;
const MAX_TURN_MS = 45_000;
const QUIET_RESTART_MS = 20_000;
const LOUD = 0.7;
const QUIET = 0.12;

/** Feeds readings every READING_MS from `from`; returns the state and every outcome that was not "none". */
function feed(levels: number[], from = 0, state: VadState = startVad(from), settings: VadSettings = LISTENING) {
  const outcomes: (VadOutcome & { at: number })[] = [];
  let current = state;
  levels.forEach((level, index) => {
    const at = from + (index + 1) * READING_MS;
    const step = vadLevel(current, level, at, settings);
    current = step.state;
    if (step.outcome.type !== "none") outcomes.push({ ...step.outcome, at });
  });
  return { state: current, outcomes };
}

const quietFor = (ms: number) => Array<number>(Math.ceil(ms / READING_MS)).fill(QUIET);

describe("liveVad", () => {
  it("starts speech only after two loud readings in a row", () => {
    expect(LISTENING.readings).toBe(2);
    expect(feed([LOUD, QUIET, LOUD]).outcomes).toEqual([]);
    const { outcomes, state } = feed([QUIET, LOUD, LOUD]);
    expect(outcomes.map((o) => o.type)).toEqual(["speech_started"]);
    // The speech began at the first loud reading of the run.
    expect(state.speechAt).toBe(2 * READING_MS);
  });

  it("ends the turn after the quiet that follows speech, when the user stopped", () => {
    const speech = [LOUD, LOUD, LOUD, LOUD];
    const { outcomes } = feed([...speech, ...quietFor(END_SILENCE_MS)]);
    const ended = outcomes.find((o) => o.type === "turn_ended");
    expect(ended).toMatchObject({ type: "turn_ended", endedAt: 4 * READING_MS, speechMs: 3 * READING_MS });
    // Not before the quiet has lasted END_SILENCE_MS.
    expect((ended?.at ?? 0) - 4 * READING_MS).toBeGreaterThanOrEqual(END_SILENCE_MS);
  });

  it("does not end the turn on a pause shorter than the quiet", () => {
    const pause = quietFor(END_SILENCE_MS - 2 * READING_MS);
    const { outcomes } = feed([LOUD, LOUD, ...pause, LOUD, LOUD]);
    expect(outcomes.map((o) => o.type)).toEqual(["speech_started"]);
  });

  it("reads a level just under the threshold as quiet", () => {
    expect(feed([LISTENING.level - 0.01, LISTENING.level - 0.01, LISTENING.level - 0.01]).outcomes).toEqual([]);
  });

  it("drops a long listen that heard nothing, so the recording starts over", () => {
    const { outcomes } = feed(quietFor(QUIET_RESTART_MS + READING_MS));
    expect(outcomes[0]?.type).toBe("no_speech");
  });

  it("never starts over while a sound under the speech level goes on, and does once it is quiet", () => {
    // A sentence that began softly was cut by the restart, and only its end was sent (S23,
    // 2026-12-18): the restart waits for quiet.
    const soft = Array<number>(Math.ceil(3_000 / READING_MS)).fill(0.3);
    const before = quietFor(QUIET_RESTART_MS - 1_000);
    const { outcomes } = feed([...before, ...soft]);
    expect(outcomes).toEqual([]);
    const after = feed([...before, ...soft, ...quietFor(1_500 + READING_MS)]).outcomes;
    expect(after[0]?.type).toBe("no_speech");
  });

  it("starts over at 40 s in a room that is never quiet", () => {
    const noisy = Array<number>(Math.ceil(40_000 / READING_MS) + 1).fill(0.3);
    expect(feed(noisy).outcomes[0]).toMatchObject({ type: "no_speech" });
    expect(feed(noisy.slice(0, -2)).outcomes).toEqual([]);
  });

  it("ends a turn that runs past the longest one", () => {
    const { outcomes } = feed(Array<number>(Math.ceil(MAX_TURN_MS / READING_MS) + 1).fill(LOUD));
    expect(outcomes.map((o) => o.type)).toContain("turn_ended");
  });

  // In a room never quiet, speech that began 38.76 s in had 6.24 s before the turn was cut
  // (voice review, 2026-12-21): the longest turn counts from the speech, and the clip says how
  // much of it came before.
  it("gives speech that began late in a listen the whole longest turn", () => {
    const lead = Array<number>(646).fill(0.3);
    const speech = Array<number>(Math.ceil(MAX_TURN_MS / READING_MS) + 1).fill(LOUD);
    const { outcomes } = feed([...lead, ...speech]);
    const ended = outcomes.find((o) => o.type === "turn_ended");
    // Readings come every READING_MS from the first: the speech's first is the 647th.
    expect(ended).toMatchObject({ type: "turn_ended", leadMs: (lead.length + 1) * READING_MS });
    expect(ended && "speechMs" in ended ? ended.speechMs : 0).toBeGreaterThanOrEqual(MAX_TURN_MS - READING_MS);
  });

  it("ends the turn when the ear fails, or drops it when nothing was said", () => {
    const spoken = feed([LOUD, LOUD, LOUD]).state;
    expect(vadCutOff(spoken, 1_000)).toEqual({ type: "turn_ended", endedAt: 1_000, speechMs: 1_000 - READING_MS, leadMs: READING_MS });
    expect(vadCutOff(startVad(0), 1_000)).toEqual({ type: "no_speech" });
  });

  it("needs a louder, longer voice over Raylem's own before it counts", () => {
    const echo = Array<number>(10).fill(0.5);
    expect(feed(echo, 0, startVad(0), OVER_PLAYBACK).outcomes).toEqual([]);
    const user = Array<number>(OVER_PLAYBACK.readings).fill(0.8);
    expect(feed(user, 0, startVad(0), OVER_PLAYBACK).outcomes.map((o) => o.type)).toEqual(["speech_started"]);
  });
});

it("listens over Raylem's voice everywhere but Android, whose mic took the reply for the user", () => {
  expect(hearsOverReply("ios")).toBe(true);
  expect(hearsOverReply("android")).toBe(false);
});

// A live talk clip goes up in one socket frame, as base64; uvicorn closes a socket whose frame
// is over `--ws-max-size` (1009), and nothing is answered (review of #3198). The longest clip is
// a noisy room's lead up to its restart, then the longest speech.
declare const __dirname: string;
describe("the longest clip", () => {
  const { readFileSync } = jest.requireActual<{ readFileSync(path: string, encoding: "utf8"): string }>("node:fs");
  const { join } = jest.requireActual<{ join(...parts: string[]): string }>("node:path");
  const repo = join(__dirname, "..", "..", "..", "..", "..", "..");
  const frameCap = (file: string) => Number(/--ws-max-size (\d+)/.exec(readFileSync(join(repo, file), "utf8"))?.[1]);

  it("fits one frame of the server's socket, at the recorder's bit rate", () => {
    const NOISE = 0.3; // over the sound a restart waits out, under speech: the lead runs longest
    let state = startVad(0);
    let at = 0;
    let ended: number | null = null;
    while (ended === null) {
      at += READING_MS;
      // Speech begins at the last reading before the noisy restart, and never stops.
      const step = vadLevel(state, at < 39_900 ? NOISE : LOUD, at, LISTENING);
      state = step.state;
      expect(step.outcome.type).not.toBe("no_speech");
      if (step.outcome.type === "turn_ended") ended = at;
    }
    expect(ended).toBeGreaterThan(80_000);
    // The recorder's preset (`voiceAudio.ts`), as the installed expo-audio sets it (an ES module
    // Jest does not load, so read).
    const presets = readFileSync(join(repo, "apps/mobile/node_modules/expo-audio/build/RecordingConstants.js"), "utf8");
    const bitRate = Number(/const HIGH_QUALITY = \{[^}]*?bitRate: (\d+)/.exec(presets)?.[1]);
    expect(bitRate).toBeGreaterThan(0);
    // Two seconds for a late meter tick or a stalled timer; the frame's JSON around the audio.
    const bytes = ((ended + 2_000) / 1000) * (bitRate / 8);
    const frame = Math.ceil(bytes / 3) * 4 + 1_024;
    for (const file of ["fly.toml", "apps/api/Dockerfile"]) expect(frame).toBeLessThan(frameCap(file));
  });
});
