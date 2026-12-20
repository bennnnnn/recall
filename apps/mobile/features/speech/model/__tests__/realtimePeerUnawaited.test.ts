/**
 * A live call that drops (or is hung up) before `connect` awaits the connection raised
 * "Uncaught (in promise) Error: Realtime voice connection failed" (its old wording) over the call screen on
 * the S23 (2026-11-07). The failure still reaches `onPeerFailed`; nothing goes unhandled.
 */
import { createRealtimePeer } from "@/features/speech/model/realtimePeer";

(globalThis as { __DEV__?: boolean }).__DEV__ = false;

jest.mock("react-native", () => ({
  Platform: { OS: "android" },
  NativeModules: { WebRTCModule: {} },
  TurboModuleRegistry: { get: (name: string) => (name === "WebRTCModule" ? {} : null) },
}));
jest.mock("expo-modules-core", () => ({ requireOptionalNativeModule: () => ({ isDevice: true }) }));
jest.mock("expo-constants", () => ({}));
jest.mock("@/lib/speech/voiceAudio", () => ({ yieldMicToWebRtc: jest.fn(async () => undefined) }));
jest.mock("react-native-webrtc", () => ({}));

type Handler = (() => void) | null;

function fakeWebRtc() {
  const pc = {
    connectionState: "new",
    iceConnectionState: "new",
    onconnectionstatechange: null as Handler,
    oniceconnectionstatechange: null as Handler,
    ontrack: null as Handler,
    addTrack: jest.fn(),
    createDataChannel: jest.fn(() => ({ readyState: "connecting", onopen: null, onclose: null, onerror: null, onmessage: null, send: jest.fn(), close: jest.fn() })),
    close: jest.fn(),
  };
  const webrtc = {
    mediaDevices: { getUserMedia: jest.fn() },
    RTCPeerConnection: jest.fn(() => pc),
    RTCSessionDescription: jest.fn(),
  };
  const stream = { getTracks: () => [], getAudioTracks: () => [] };
  return { pc, webrtc, stream };
}

it("lets a peer that fails before anyone awaits it fail quietly, still telling its handler", async () => {
  const unhandled = jest.fn();
  process.on("unhandledRejection", unhandled);
  try {
    const { pc, webrtc, stream } = fakeWebRtc();
    const onPeerFailed = jest.fn();
    createRealtimePeer(webrtc as never, stream as never, {
      onOpen: jest.fn(),
      onMessage: jest.fn(),
      onPeerFailed,
      onChannelFailed: jest.fn(),
    });
    pc.connectionState = "failed";
    pc.onconnectionstatechange?.();
    // Let the rejection reach the runtime's unhandled check.
    await new Promise<void>((resolve) => setTimeout(resolve, 0));
    await new Promise<void>((resolve) => setImmediate(() => resolve()));
    expect(onPeerFailed).toHaveBeenCalledWith("WebRTC transcription connection failed");
    expect(unhandled).not.toHaveBeenCalled();
  } finally {
    process.off("unhandledRejection", unhandled);
  }
});

it("stops remaining tracks and releases the microphone even when native cleanup throws", () => {
  const { pc, webrtc, stream } = fakeWebRtc();
  const fail = () => { throw new Error("native close"); };
  const stop = jest.fn();
  const release = jest.fn();
  pc.close.mockImplementation(fail);
  const mic = { ...stream, getTracks: () => [{ stop: fail }, { stop }], release };
  const peer = createRealtimePeer(webrtc as never, mic as never, {
    onOpen: jest.fn(), onMessage: jest.fn(), onPeerFailed: jest.fn(), onChannelFailed: jest.fn(),
  });
  peer.close();
  expect(stop).toHaveBeenCalledTimes(1);
  expect(pc.close).toHaveBeenCalledTimes(1);
  expect(release).toHaveBeenCalledTimes(1);
});
