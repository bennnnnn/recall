import { createStreamEar, type EarlySpeech } from "@/features/speech/model/liveStreamEar";

type MicHandlers = { onSamples: (samples: Int16Array, rate: number) => void; onEnded: (heard: boolean) => void };
let mic: MicHandlers;
const mockStop = jest.fn(async () => undefined);
const mockStart = jest.fn(async (handlers: MicHandlers) => {
  mic = handlers;
  return { stop: mockStop };
});
jest.mock("@/lib/speech/micStream", () => ({ startMicStream: (handlers: MicHandlers) => mockStart(handlers) }));
jest.mock("expo-modules-core", () => ({ Platform: { OS: "ios" }, requireOptionalNativeModule: () => null }));
jest.mock("expo-file-system/legacy", () => ({}));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));

const RATE = 16_000;
/** Heard, but under the level that counts as speech. */
const SOFT = 160;
let clock = 1_000_000;

/** `ms` of sound at one loudness, a tenth of a second at a time, as the phone hands it over. */
function hear(amplitude: number, ms: number, rate = RATE) {
  for (let heard = 0; heard < ms; heard += 100) {
    clock += 100;
    mic.onSamples(new Int16Array(rate / 10).fill(amplitude), rate);
  }
}
const speak = (ms: number) => hear(9_000, ms);
const quiet = (ms: number) => hear(10, ms);
const seconds = (speech: EarlySpeech) => atob(speech.audioBase64).length / 2 / RATE;

function ear() {
  const heard = {
    onPause: jest.fn<void, [EarlySpeech]>(), onFailed: jest.fn(), onUtterance: jest.fn(),
    onNoSpeech: jest.fn(), onBargeIn: jest.fn(), onError: jest.fn(),
  };
  return { ear: createStreamEar(heard, () => clock), heard };
}

beforeEach(() => jest.clearAllMocks());

it("sends what was said at a short pause, before the turn ends", async () => {
  const { ear: live, heard } = ear();
  await live.listen("listening");
  quiet(5_000);
  speak(1_000);
  quiet(300);
  expect(heard.onPause).toHaveBeenCalledTimes(1);
  expect(heard.onUtterance).not.toHaveBeenCalled();
  const sent = heard.onPause.mock.calls[0]![0];
  expect(sent.sampleRate).toBe(RATE);
  // The words, their pause, and a short lead: never the five quiet seconds before them.
  expect(seconds(sent)).toBeGreaterThan(1.5);
  expect(seconds(sent)).toBeLessThan(2.1);
  quiet(400);
  expect(heard.onPause).toHaveBeenCalledTimes(1);
  expect(heard.onUtterance).toHaveBeenCalledTimes(1);
  const [utterance, endedAt, speechMs] = heard.onUtterance.mock.calls[0]!;
  expect(utterance.early).toBe(sent.id);
  expect(utterance.leadMs).toBeGreaterThan(400);
  expect(utterance.leadMs).toBeLessThan(700);
  expect(clock - endedAt).toBeGreaterThanOrEqual(550);
  expect(speechMs).toBeGreaterThan(900);
  expect(mockStop).toHaveBeenCalledTimes(1);
});

it("sends only the new sound when the user goes on after a pause", async () => {
  const { ear: live, heard } = ear();
  await live.listen("listening");
  speak(1_000);
  quiet(300);
  speak(500);
  quiet(700);
  const [first, second] = heard.onPause.mock.calls.map(([speech]) => speech);
  expect(heard.onPause).toHaveBeenCalledTimes(2);
  expect(second!.id).toBe(first!.id);
  expect(seconds(second!)).toBeLessThan(1.1);
  expect(heard.onUtterance).toHaveBeenCalledTimes(1);
});

it("hands over to the recorded clip where the microphone cannot be streamed", async () => {
  const { ear: live, heard } = ear();
  mockStart.mockRejectedValueOnce(new Error("mic_stream_unavailable"));
  await live.listen("listening");
  expect(heard.onFailed).toHaveBeenCalledTimes(1);
  expect(heard.onError).not.toHaveBeenCalled();
});

it("hears nothing once stopped by the call", async () => {
  const { ear: live, heard } = ear();
  await live.listen("listening");
  await live.stop();
  speak(1_000);
  quiet(1_000);
  expect(heard.onPause).not.toHaveBeenCalled();
});

const settled = () => new Promise<void>((resolve) => { setImmediate(() => resolve()); });

it("listens again when a headset comes or goes, and says the microphone stopped the second time in a row", async () => {
  const { ear: live, heard } = ear();
  await live.listen("listening");
  mic.onEnded(true);
  await settled();
  expect(heard.onNoSpeech).toHaveBeenCalledTimes(1);
  expect(heard.onError).not.toHaveBeenCalled();
  await live.listen("listening");
  mic.onEnded(true);
  await settled();
  expect(heard.onError).toHaveBeenCalledTimes(1);
  expect(heard.onNoSpeech).toHaveBeenCalledTimes(1);
});

it("counts a stopped microphone afresh after a turn was heard", async () => {
  const { ear: live, heard } = ear();
  await live.listen("listening");
  mic.onEnded(true);
  await live.listen("listening");
  speak(1_000);
  quiet(1_000);
  expect(heard.onUtterance).toHaveBeenCalledTimes(1);
  await live.listen("listening");
  mic.onEnded(true);
  expect(heard.onError).not.toHaveBeenCalled();
});

it("does not listen again after a stopped microphone once the call has ended", async () => {
  const { ear: live, heard } = ear();
  await live.listen("listening");
  mic.onEnded(true);
  await live.stop();
  await settled();
  expect(heard.onNoSpeech).not.toHaveBeenCalled();
});

it("keeps the soft start of a sentence that grows louder", async () => {
  const { ear: live, heard } = ear();
  await live.listen("listening");
  quiet(3_000);
  hear(SOFT, 2_000);
  expect(heard.onPause).not.toHaveBeenCalled();
  speak(1_000);
  quiet(300);
  const sent = seconds(heard.onPause.mock.calls[0]![0]);
  expect(sent).toBeGreaterThan(3.2);
  expect(sent).toBeLessThan(4.2);
});

it("sends a long run of speech in parts, at 16 kHz whatever the phone records", async () => {
  const { ear: live, heard } = ear();
  await live.listen("listening");
  hear(9_000, 25_000, 48_000);
  hear(10, 300, 48_000);
  const sent = heard.onPause.mock.calls.map(([speech]) => speech);
  expect(sent.map((speech) => speech.more)).toEqual([true, true, undefined]);
  expect(sent.every((speech) => speech.sampleRate === RATE)).toBe(true);
  expect(Math.max(...sent.map((speech) => speech.audioBase64.length))).toBeLessThan(500_000);
  expect(sent.reduce((sum, speech) => sum + seconds(speech), 0)).toBeCloseTo(25.25, 1);
});

it("sends the soft words that follow a pause before the turn ends", async () => {
  const { ear: live, heard } = ear();
  await live.listen("listening");
  speak(1_000);
  quiet(300);
  hear(SOFT, 300);
  expect(heard.onUtterance).toHaveBeenCalledTimes(1);
  expect(heard.onPause).toHaveBeenCalledTimes(2);
  expect(seconds(heard.onPause.mock.calls[1]![0])).toBeGreaterThan(0.2);
  expect(heard.onPause.mock.invocationCallOrder[1]).toBeLessThan(heard.onUtterance.mock.invocationCallOrder[0]!);
});

it("sends nothing again for a room that hums on after the pause", async () => {
  const { ear: live, heard } = ear();
  await live.listen("listening");
  hear(0, 100);
  hear(SOFT, 1_000);
  speak(1_000);
  hear(SOFT, 700);
  expect(heard.onUtterance).toHaveBeenCalledTimes(1);
  expect(heard.onPause).toHaveBeenCalledTimes(1);
});

it("sends the rest of a sentence that ends softly, straight into its pause", async () => {
  const { ear: live, heard } = ear();
  await live.listen("listening");
  hear(40, 1_000);
  speak(1_000);
  hear(SOFT, 700);
  expect(heard.onUtterance).toHaveBeenCalledTimes(1);
  expect(heard.onPause).toHaveBeenCalledTimes(2);
});

it("hands over to the recorded clip when the microphone never gave a sound", async () => {
  const { ear: live, heard } = ear();
  await live.listen("listening");
  mic.onEnded(false);
  expect(heard.onFailed).toHaveBeenCalledTimes(1);
  expect(heard.onError).not.toHaveBeenCalled();
});

it("sends speech up as it is said while the chat shows, and only then", async () => {
  const { heard } = ear();
  let shown = false;
  const live = createStreamEar({ ...heard, wordsShown: () => shown }, () => clock);
  await live.listen("listening");
  speak(2_000);
  expect(heard.onPause).not.toHaveBeenCalled();
  shown = true;
  speak(2_100);
  const parts = heard.onPause.mock.calls.map(([speech]) => speech);
  expect(parts.length).toBeGreaterThanOrEqual(3);
  expect(parts.every((speech) => speech.show && speech.more)).toBe(true);
  heard.onPause.mockClear();
  // The pause sends the rest once, as ever, and its silence sends nothing more.
  quiet(500);
  expect(heard.onPause.mock.calls.map(([speech]) => [speech.more, speech.show])).toEqual([[undefined, undefined]]);
});
