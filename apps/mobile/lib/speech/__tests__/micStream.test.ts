import { startMicStream } from "@/lib/speech/micStream";

type Listener = (buffer: { data: ArrayBuffer; sampleRate: number }) => void;
const mockStart = jest.fn(async () => undefined);
let mockListener: Listener = () => undefined;

jest.mock("react-native", () => ({ Platform: { OS: "ios" } }));
jest.mock("@/lib/speech/voiceAudio", () => ({
  preparePlaybackAudioMode: jest.fn(async () => undefined),
  loadExpoAudio: () => ({
    setAudioModeAsync: jest.fn(async () => undefined),
    AudioModule: {
      AudioStream: class {
        start = mockStart;
        stop = jest.fn();
        release = jest.fn();
        addListener = (_event: string, listener: Listener) => {
          mockListener = listener;
          return { remove: jest.fn() };
        };
      },
    },
  }),
}));

beforeEach(() => {
  jest.useFakeTimers();
  mockStart.mockClear();
});
afterEach(() => jest.useRealTimers());

// expo-audio on iOS turns the session off 100 ms after a clip ends, a microphone just opened or not.
it("opens on an iPhone only after the last clip's session has been let go", async () => {
  const opening = startMicStream({ onSamples: jest.fn(), onEnded: jest.fn() });
  await jest.advanceTimersByTimeAsync(110);
  expect(mockStart).not.toHaveBeenCalled();
  await jest.advanceTimersByTimeAsync(100);
  await opening;
  expect(mockStart).toHaveBeenCalledTimes(1);
});

it.each([false, true])("says whether it had heard anything when it goes quiet: %s", async (heard) => {
  const onEnded = jest.fn();
  const opening = startMicStream({ onSamples: jest.fn(), onEnded });
  await jest.advanceTimersByTimeAsync(200);
  await opening;
  if (heard) mockListener({ data: new ArrayBuffer(4), sampleRate: 16_000 });
  await jest.advanceTimersByTimeAsync(3_100);
  expect(onEnded).toHaveBeenCalledWith(heard);
});
