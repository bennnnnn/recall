import { createLiveEar } from "@/features/speech/model/liveEar";

// A recorder the system stops mid-listen (a call, another app, a headset gone) sends no level
// again, and the VAD waited on levels for ever: the call stayed "listening" (voice review,
// 2026-12-21). The ear now ends the call, saying the microphone could not be used.

const endedListeners: (() => void)[] = [];
const mockStop = jest.fn(async () => "file:///clip.m4a");
const mockDelete = jest.fn(async (_uri: string | null) => undefined);

jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));
jest.mock("@/lib/speech/voiceAudio", () => ({
  startVoiceRecording: async () => ({
    stop: () => mockStop(),
    subscribeMetering: () => () => undefined,
    subscribeEnded: (listener: () => void) => {
      endedListeners.push(listener);
      return () => endedListeners.splice(endedListeners.indexOf(listener), 1);
    },
  }),
  deleteVoiceRecording: (uri: string | null) => mockDelete(uri),
}));

function handlers() {
  return { onUtterance: jest.fn(), onNoSpeech: jest.fn(), onBargeIn: jest.fn(), onError: jest.fn() };
}

async function settle() {
  for (let i = 0; i < 5; i += 1) await Promise.resolve();
}

beforeEach(() => {
  jest.clearAllMocks();
  endedListeners.length = 0;
});

it("ends the call when the system stops the recorder mid-listen, and lets the clip go", async () => {
  const on = handlers();
  const ear = createLiveEar(on);
  await ear.listen("listening");
  endedListeners.forEach((listener) => listener());
  await settle();
  expect(on.onError).toHaveBeenCalledTimes(1);
  expect((on.onError.mock.calls[0]?.[0] as Error).message).toBe("microphone_stopped");
  expect(mockDelete).toHaveBeenCalledWith("file:///clip.m4a");
});

it("says nothing for a recording the ear itself stopped", async () => {
  const on = handlers();
  const ear = createLiveEar(on);
  await ear.listen("listening");
  const late = [...endedListeners];
  await ear.stop();
  expect(endedListeners).toEqual([]);
  late.forEach((listener) => listener());
  await settle();
  expect(on.onError).not.toHaveBeenCalled();
});
