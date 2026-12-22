import type { EarHandlers } from "@/features/speech/model/liveEar";
import { startLiveTalkCall } from "@/features/speech/model/liveTalkCall";

// A clip's upload reads its file first; a tap or a hang-up in that time ends the turn, so the
// clip read afterwards must not reach the server (voice review, 2026-12-21).

let earHandlers!: EarHandlers;
const mockSendTurn = jest.fn((_turn: unknown) => true);
const mockInterrupt = jest.fn();
const mockDelete = jest.fn(async (_uri: string | null) => undefined);
let finishRead: (value: string | null) => void = () => undefined;

jest.mock("@/features/speech/model/liveDictation", () => ({ isLiveDictationAvailable: () => false }));
jest.mock("@/features/speech/model/liveListenEar", () => ({ openListenEar: jest.fn() }));
jest.mock("@/features/speech/model/liveEar", () => ({
  createLiveEar: (handlers: EarHandlers) => {
    earHandlers = handlers;
    const idle = async () => undefined;
    return { hearsOverPlayback: false, listen: idle, keep: () => undefined, endNow: () => undefined, stop: idle, close: idle };
  },
}));
jest.mock("@/features/speech/model/livePlayback", () => ({
  createLivePlayback: () => ({ enqueue: jest.fn(), finishTurn: jest.fn(), stop: jest.fn() }),
}));
jest.mock("@/features/speech/model/liveTalkSocket", () => ({
  LiveTalkConnectError: class extends Error {},
  connectLiveTalk: async () => ({
    connection: {
      sendTurn: (turn: unknown) => mockSendTurn(turn),
      listen: jest.fn(),
      interrupt: () => mockInterrupt(),
      heard: jest.fn(),
      end: jest.fn(),
    },
    ready: { live_listen: false },
  }),
}));
jest.mock("@/lib/api/client", () => ({ freshAccessToken: async (token: string) => token }));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));
jest.mock("@/lib/speech/voiceAudio", () => ({
  readRecordingBase64: () => new Promise<string | null>((resolve) => { finishRead = resolve; }),
  deleteVoiceRecording: (uri: string | null) => mockDelete(uri),
}));

async function callWithClipBeingRead() {
  const call = await startLiveTalkCall({
    chatId: "chat-1", token: "tok", language: "en", model: null, clientTimezone: null,
    onView: jest.fn(), onThread: jest.fn(), onSay: jest.fn(), onClosed: jest.fn(),
  });
  earHandlers.onUtterance({ file: "file:///turn.m4a", leadMs: 300 }, Date.now(), 1_200);
  return call;
}

/** The read finishes and every await after it runs. */
async function readFinishes() {
  finishRead("QUJD");
  for (let i = 0; i < 5; i += 1) await Promise.resolve();
}

beforeEach(() => {
  jest.clearAllMocks();
});

it("sends a clip whose turn is still open once it is read", async () => {
  await callWithClipBeingRead();
  await readFinishes();
  expect(mockSendTurn).toHaveBeenCalledTimes(1);
  expect(mockSendTurn.mock.calls[0]?.[0]).toMatchObject({ audioBase64: "QUJD", leadMs: 300 });
});

it("sends nothing when the user tapped while the clip was read, and deletes the clip", async () => {
  const call = await callWithClipBeingRead();
  call.tap();
  expect(mockInterrupt).toHaveBeenCalledTimes(1);
  await readFinishes();
  expect(mockSendTurn).not.toHaveBeenCalled();
  expect(mockDelete).toHaveBeenCalledWith("file:///turn.m4a");
});

it("sends nothing when the call was hung up while the clip was read", async () => {
  const call = await callWithClipBeingRead();
  call.hangUp();
  await readFinishes();
  expect(mockSendTurn).not.toHaveBeenCalled();
});
