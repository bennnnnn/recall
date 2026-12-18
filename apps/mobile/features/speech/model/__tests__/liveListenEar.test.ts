/**
 * Live talk's transcriber ear (`liveListenEar.ts`): the VAD reads the call's mic level, the
 * turn's end commits its audio and hands up the session's final words; speech over Raylem's
 * voice is a barge-in where it listens over that voice (not on Android); a turn with no words is none; and a session that fails
 * mid-call says so, so the call can fall back to the clip ear.
 */
import { listenLevel, openListenEar } from "@/features/speech/model/liveListenEar";

type PeerHandlers = {
  onMessage: (event: Record<string, unknown>) => void;
  onPeerFailed: (message: string) => void;
  onChannelFailed: (message: string) => void;
};

const peer = {
  handlers: null as PeerHandlers | null,
  level: 0.001,
  sent: [] as Record<string, unknown>[],
  closed: false,
  offerSdp: "",
};
const track = { enabled: true };

jest.mock("react-native", () => ({ Platform: { OS: "ios" } }));

jest.mock("@/lib/speech/voiceAudio", () => ({
  // Loud (over -10 dBFS) or quiet, on the 0 to 1 scale the VAD reads.
  meteringLevel: (db?: number) => (db == null ? 0 : db > -10 ? 0.9 : 0.05),
}));

jest.mock("@/features/speech/model/realtimePeer", () => ({
  loadWebRtc: () => ({}),
  webRtcMicConstraints: () => ({}),
  openRealtimeMicrophone: async () => ({ stream: {}, audioTracks: [track] }),
  createRealtimePeer: (_webrtc: unknown, _stream: unknown, handlers: PeerHandlers) => {
    peer.handlers = handlers;
    return {
      createOffer: async () => "v=0 offer",
      connect: async (
        _token: string,
        _id: string,
        offer: string,
        _signal: unknown,
        exchange: (t: string, body: { callId: string; sdp: string }, ms: number) => Promise<{ sdp: string }>,
      ) => {
        peer.offerSdp = (await exchange("", { callId: "", sdp: offer }, 0)).sdp;
      },
      send: (payload: Record<string, unknown>) => peer.sent.push(payload),
      micLevel: async () => peer.level,
      closeChannel: () => undefined,
      close: () => {
        peer.closed = true;
      },
    };
  },
}));

function handlers() {
  return {
    onUtterance: jest.fn(),
    onNoSpeech: jest.fn(),
    onBargeIn: jest.fn(),
    onError: jest.fn(),
    onFailed: jest.fn(),
  };
}

async function open(on = handlers()) {
  const ear = await openListenEar({ exchange: async (offer) => `answer to ${offer}`, handlers: on });
  return { ear, on };
}

/** `ms` of readings at the given call level. */
async function speak(level: number, ms: number) {
  peer.level = level;
  await jest.advanceTimersByTimeAsync(ms);
}

beforeEach(() => {
  jest.useFakeTimers();
  peer.handlers = null;
  peer.level = 0.001;
  peer.sent = [];
  peer.closed = false;
  track.enabled = true;
});

afterEach(() => jest.useRealTimers());

it("opens its session through the exchange it is given, the mic silent till it listens", async () => {
  const { ear } = await open();
  expect(peer.offerSdp).toBe("answer to v=0 offer");
  expect(track.enabled).toBe(false);
  expect(ear.hearsOverPlayback).toBe(true);
  await ear.listen("listening");
  expect(track.enabled).toBe(true);
  // A fresh turn drops what the session held (Raylem's voice, a pause).
  expect(peer.sent).toEqual([{ type: "input_audio_buffer.clear" }]);
  await ear.close();
});

it("commits the turn when the user stops and hands up the session's final words", async () => {
  const { ear, on } = await open();
  await ear.listen("listening");
  await speak(0.9, 600);
  await speak(0.001, 1_000);
  expect(peer.sent).toContainEqual({ type: "input_audio_buffer.commit" });
  expect(track.enabled).toBe(false);
  peer.handlers?.onMessage({ type: "conversation.item.input_audio_transcription.delta", item_id: "i1", delta: "Hel" });
  peer.handlers?.onMessage({ type: "input_audio_buffer.committed", item_id: "i1", previous_item_id: null });
  peer.handlers?.onMessage({ type: "conversation.item.input_audio_transcription.completed", item_id: "i1", transcript: "Hello there" });
  await jest.advanceTimersByTimeAsync(0);
  expect(on.onUtterance).toHaveBeenCalledTimes(1);
  const [utterance, , speechMs] = on.onUtterance.mock.calls[0];
  expect(utterance).toEqual({ text: "Hello there" });
  expect(speechMs).toBeGreaterThan(0);

  // The next turn never takes the last one's late words.
  await ear.listen("listening");
  peer.handlers?.onMessage({ type: "conversation.item.input_audio_transcription.completed", item_id: "i1", transcript: "Hello there" });
  await speak(0.9, 600);
  await speak(0.001, 1_000);
  peer.handlers?.onMessage({ type: "input_audio_buffer.committed", item_id: "i2", previous_item_id: "i1" });
  peer.handlers?.onMessage({ type: "conversation.item.input_audio_transcription.completed", item_id: "i2", transcript: "And you?" });
  await jest.advanceTimersByTimeAsync(0);
  expect(on.onUtterance.mock.calls[1][0]).toEqual({ text: "And you?" });
  await ear.close();
});

it("calls a turn the session heard no words in no speech", async () => {
  const { ear, on } = await open();
  await ear.listen("listening");
  await speak(0.9, 600);
  await speak(0.001, 1_000);
  peer.handlers?.onMessage({ type: "error", error: { code: "input_audio_buffer_commit_empty" } });
  await jest.advanceTimersByTimeAsync(0);
  expect(on.onNoSpeech).toHaveBeenCalledTimes(1);
  expect(on.onUtterance).not.toHaveBeenCalled();
  await ear.close();
});

it("hears the user over Raylem's voice as a barge-in, and keeps the turn going", async () => {
  const { ear, on } = await open();
  await ear.listen("over_playback");
  await speak(0.9, 500);
  expect(on.onBargeIn).toHaveBeenCalledTimes(1);
  ear.keep();
  await speak(0.001, 1_000);
  expect(peer.sent).toContainEqual({ type: "input_audio_buffer.commit" });
  await ear.close();
});

it("says when its session fails mid-call, and lets the mic go", async () => {
  const { ear, on } = await open();
  await ear.listen("listening");
  peer.handlers?.onPeerFailed("WebRTC transcription connection failed");
  expect(on.onFailed).toHaveBeenCalledWith(expect.objectContaining({ message: "WebRTC transcription connection failed" }));
  expect(peer.closed).toBe(true);
  expect(track.enabled).toBe(false);
  await ear.close();
});

it("reads the call's linear level on the recorder's scale", () => {
  expect(listenLevel(null)).toBe(0);
  expect(listenLevel(0)).toBe(0);
  expect(listenLevel(0.9)).toBe(0.9);
  expect(listenLevel(0.01)).toBe(0.05);
});

it("sends the words it heard as the turn when its session fails while it waits for the final text", async () => {
  const { ear, on } = await open();
  await ear.listen("listening");
  await speak(0.9, 600);
  await speak(0.001, 1_000);
  peer.handlers?.onMessage({ type: "conversation.item.input_audio_transcription.delta", item_id: "i1", delta: "ok thanks bye" });
  peer.handlers?.onPeerFailed("WebRTC transcription connection failed");
  await jest.advanceTimersByTimeAsync(0);
  expect(on.onUtterance).toHaveBeenCalledTimes(1);
  expect(on.onUtterance.mock.calls[0][0]).toEqual({ text: "ok thanks bye" });
  expect(on.onFailed).toHaveBeenCalledTimes(1);
  await ear.close();
});

it("sends nothing when its session fails before the user said a word", async () => {
  const { ear, on } = await open();
  await ear.listen("listening");
  peer.handlers?.onPeerFailed("WebRTC transcription connection failed");
  expect(on.onUtterance).not.toHaveBeenCalled();
  expect(on.onFailed).toHaveBeenCalledTimes(1);
  await ear.close();
});
