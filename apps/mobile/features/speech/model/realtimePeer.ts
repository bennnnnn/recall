import { NativeModules, Platform, TurboModuleRegistry } from "react-native";

import { exchangeRealtimeSdp, type SdpExchange } from "@/features/speech/model/realtimeSdp";
import { reportFailure } from "@/lib/sentry";
import { isPhysicalDevice } from "@/lib/expoRuntime";
import { yieldMicToWebRtc } from "@/lib/speech/voiceAudio";
import { markMicClosed, markMicOpen } from "@/features/speech/model/openMics";

/*
 * react-native-webrtc loads optionally at runtime (dev builds only), so these
 * describe just the members this file touches instead of importing its types.
 */
type WebRtcTrack = {
  id?: string;
  kind?: string;
  enabled: boolean;
  muted?: boolean;
  readyState?: string;
  stop: () => void;
  /** react-native-webrtc's remote playback volume; not on every build. */
  _setVolume?: (volume: number) => void;
};

type WebRtcStream = {
  getTracks: () => WebRtcTrack[];
  getAudioTracks: () => WebRtcTrack[];
  /** Frees the native stream and its tracks (react-native-webrtc). */
  release?: () => void;
};

/**
 * A track's `stop()` only flags it: the native stream, track and source stay in
 * WebRTCModule until `release()`, one more per session and per failed connect
 * (code-health audit LEAK-06).
 */
function releaseStream(stream: WebRtcStream): void {
  markMicClosed(stream);
  try {
    stream.release?.();
  } catch {
    /* already released */
  }
}

type WebRtcSessionDescription = { sdp?: string };

type WebRtcDataChannel = {
  readyState?: string;
  send: (data: string) => void;
  close: () => void;
  onopen?: () => void;
  onclose?: () => void;
  onerror?: () => void;
  onmessage?: (message: { data?: unknown }) => void;
};

type WebRtcTrackEvent = { track?: WebRtcTrack; streams?: WebRtcStream[] };

type WebRtcPeerConnection = {
  connectionState?: string;
  iceConnectionState?: string;
  iceGatheringState?: string;
  localDescription?: WebRtcSessionDescription | null;
  ontrack?: (event: WebRtcTrackEvent) => void;
  onconnectionstatechange?: () => void;
  oniceconnectionstatechange?: () => void;
  addEventListener?: (type: string, listener: () => void) => void;
  removeEventListener?: (type: string, listener: () => void) => void;
  addTrack: (track: WebRtcTrack, stream: WebRtcStream) => void;
  createDataChannel: (label: string) => WebRtcDataChannel;
  createOffer: () => Promise<WebRtcSessionDescription>;
  setLocalDescription: (description: WebRtcSessionDescription) => Promise<void>;
  setRemoteDescription: (description: WebRtcSessionDescription) => Promise<void>;
  getReceivers?: () => { track?: WebRtcTrack | null }[];
  /** The call's statistics (an `RTCStatsReport`, a Map of reports). */
  getStats?: () => Promise<unknown>;
  close: () => void;
};

type NativeWebRtc = {
  __WEBRTC_STUB__?: boolean;
  mediaDevices: {
    getUserMedia: (constraints: object) => Promise<WebRtcStream>;
  };
  RTCPeerConnection: new (config?: object) => WebRtcPeerConnection;
  RTCSessionDescription: new (init: { type: string; sdp: string }) => WebRtcSessionDescription;
};

type RealtimePeerHandlers = {
  onOpen: () => void;
  onMessage: (event: Record<string, unknown>) => void;
  onPeerFailed: (message: string) => void;
  onChannelFailed: (message: string) => void;
};

type RealtimePeer = {
  send: (payload: Record<string, unknown>) => void;
  /** The local offer, after ICE gathering off iOS. */
  createOffer: () => Promise<string>;
  /**
   * Exchanges SDP through Recall's API for the minted session and waits for the data channel.
   * `signal` (the hang-up) cancels the exchange's request; `exchange` is the route that opens
   * the call (live dictation's).
   */
  connect: (
    token: string,
    sessionId: string,
    offerSdp: string,
    signal: AbortSignal | undefined,
    exchange: SdpExchange,
  ) => Promise<void>;
  /** The mic's level, 0 to 1, from the call's statistics; null where the build reports none. */
  micLevel: () => Promise<number | null>;
  closeChannel: () => void;
  /** Silences remote audio, stops the mic and closes the peer. */
  close: () => void;
};

/** react-native-webrtc may deliver data-channel payloads as a string or bytes. */
function dataChannelText(data: unknown): string | null {
  if (typeof data === "string") return data;
  if (data instanceof ArrayBuffer || ArrayBuffer.isView(data)) return new TextDecoder().decode(data);
  return null;
}

const ICE_GATHER_TIMEOUT_MS = 2_500;
const CONNECTION_TIMEOUT_MS = 10_000;
const DEBUG_PREFIX = "[Dictation/WebRTC]";

/**
 * VoiceProcessing IO can deadlock CoreAudio on the iOS Simulator when
 * expo-audio has also touched the session. Only the Simulator uses the
 * half-duplex workaround; physical iOS/Android devices need AEC for barge-in.
 * If ExpoDevice is not in this binary, use the Simulator path so Live Talk
 * can start until the next native rebuild.
 */
export function webRtcMicConstraints(): {
  echoCancellation: boolean;
  noiseSuppression: boolean;
  autoGainControl: boolean;
} {
  if (Platform.OS === "ios" && isPhysicalDevice() !== true) {
    return { echoCancellation: false, noiseSuppression: false, autoGainControl: false };
  }
  return { echoCancellation: true, noiseSuppression: true, autoGainControl: true };
}

export function debugRealtime(stage: string, detail?: unknown): void {
  if (!__DEV__) return;
  if (detail === undefined) {
    console.info(`${DEBUG_PREFIX} ${stage}`);
  } else {
    console.info(`${DEBUG_PREFIX} ${stage}`, detail);
  }
}

function isWebRtcLinked(): boolean {
  try {
    if (TurboModuleRegistry.get("WebRTCModule") != null) return true;
  } catch {
    /* Expo Go / incomplete RN mock */
  }
  return Boolean((NativeModules as Record<string, unknown> | undefined)?.WebRTCModule);
}

export function loadWebRtc(): NativeWebRtc | null {
  // Expo Go fatals on require("react-native-webrtc") even inside try/catch.
  // Probe the native registry first — same pattern as getPreviewWebView.
  if (!isWebRtcLinked()) return null;
  try {
    // Native module: Live Talk requires a rebuilt dev client, not Expo Go.
    // eslint-disable-next-line @typescript-eslint/no-require-imports -- loaded after the native probe; an import crashes Expo Go
    const webrtc = require("react-native-webrtc") as NativeWebRtc;
    if (webrtc.__WEBRTC_STUB__) return null;
    return webrtc;
  } catch {
    return null;
  }
}

function sendRealtimePayload(channel: WebRtcDataChannel, payload: Record<string, unknown>) {
  if (channel.readyState !== "open" || typeof channel.send !== "function") return;
  try {
    channel.send(JSON.stringify(payload));
  } catch {
    /* best-effort */
  }
}

async function waitForIceGathering(pc: WebRtcPeerConnection): Promise<void> {
  if (pc.iceGatheringState === "complete") return;
  await new Promise<void>((resolve) => {
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      try {
        pc.removeEventListener?.("icegatheringstatechange", onStateChange);
      } catch {
        /* best-effort */
      }
      resolve();
    };
    const onStateChange = () => {
      debugRealtime("ice-gathering", pc.iceGatheringState);
      if (pc.iceGatheringState === "complete") finish();
    };
    const timer = setTimeout(finish, ICE_GATHER_TIMEOUT_MS);
    pc.addEventListener?.("icegatheringstatechange", onStateChange);
  });
}

function enableRemoteAudioTrack(track: WebRtcTrack | null | undefined): void {
  if (!track || track.kind !== "audio") return;
  try {
    track.enabled = true;
  } catch {
    /* remote audio is still auto-rendered by react-native-webrtc */
  }
  try {
    if (typeof track._setVolume === "function") track._setVolume(1);
  } catch {
    /* best-effort */
  }
}

/** Stops the mic's tracks and frees its native stream. */
export function closeRealtimeMicrophone(stream: WebRtcStream): void {
  stopTracks(stream);
  releaseStream(stream);
}

function stopTracks(stream: WebRtcStream): void {
  try {
    for (const track of stream.getTracks()) {
      try { track.stop(); } catch (error) { reportFailure("live_talk", error); }
    }
  } catch (error) { reportFailure("live_talk", error); }
}

function closePeer(pc: WebRtcPeerConnection | null): void {
  try { pc?.close(); } catch (error) { reportFailure("live_talk", error); }
}

/**
 * Hands the mic from expo-audio to WebRTC; throws microphone_unavailable without an audio
 * track. That is the device (the mic in use or missing), not an app without WebRTC.
 * `keepRecorder`: the composer's recording runs on beside the call until the take hands the
 * mic over itself (`liveTake.ts`), so nothing said while the call connects is lost.
 */
export async function openRealtimeMicrophone(
  webrtc: NativeWebRtc,
  audio: object,
  options: { keepRecorder?: boolean } = {},
): Promise<{ stream: WebRtcStream; audioTracks: WebRtcTrack[] }> {
  if (!options.keepRecorder) await yieldMicToWebRtc();
  debugRealtime("requesting-microphone", { platform: Platform.OS });
  const stream = await webrtc.mediaDevices.getUserMedia({ audio, video: false });
  markMicOpen(stream);
  const audioTracks = stream.getAudioTracks();
  if (audioTracks.length === 0) {
    closeRealtimeMicrophone(stream);
    throw new Error("microphone_unavailable");
  }
  debugRealtime("microphone-ready", {
    tracks: audioTracks.length,
    enabled: audioTracks.map((track) => track.enabled),
    readyState: audioTracks.map((track) => track.readyState),
  });
  return { stream, audioTracks };
}

async function createLocalOffer(pc: WebRtcPeerConnection): Promise<string> {
  const offer = await pc.createOffer();
  await pc.setLocalDescription(offer);
  // iOS Simulator SIGABRTs in AURemoteIO when setRemoteDescription is
  // applied after ICE gathering (candidates in the offer). Trickle from
  // the answer is enough; ICE still reaches connected without them.
  if (Platform.OS !== "ios") {
    await waitForIceGathering(pc);
  }
  const offerSdp = String(offer.sdp || "");
  const localSdp = String(pc.localDescription?.sdp || "");
  const sdp = offerSdp || localSdp;
  if (!sdp) throw new Error("Could not create realtime audio offer");
  debugRealtime("sending-sdp", {
    transport: "direct-ephemeral",
    hasAudio: sdp.includes("m=audio"),
    hasData: sdp.includes("m=application"),
    hasCandidate: sdp.includes("a=candidate"),
    gathering: pc.iceGatheringState,
  });
  return sdp;
}

/**
 * Resolves when the data channel opens and rejects on the first peer, ICE or
 * channel failure, whichever comes first; later ones still reach handlers.
 */
function watchConnection(
  pc: WebRtcPeerConnection,
  dataChannel: WebRtcDataChannel,
  handlers: RealtimePeerHandlers,
): Promise<void> {
  let connectionSettled = false;
  let resolveConnected: (() => void) | null = null;
  let rejectConnected: ((error: Error) => void) | null = null;
  const connectedPromise = new Promise<void>((resolve, reject) => {
    resolveConnected = resolve;
    rejectConnected = reject;
  });
  // The call can fail or be hung up before `connect` awaits this; its rejection then had no
  // reader and surfaced as "Uncaught (in promise) WebRTC transcription connection failed". The
  // failure still reaches `handlers.onPeerFailed` and any later await. This reader logs it.
  connectedPromise.catch((error: Error) => debugRealtime("connection-failed", error.message));
  const failConnection = (message: string) => {
    if (connectionSettled) return;
    connectionSettled = true;
    rejectConnected?.(new Error(message));
  };
  const failPeer = (message: string) => {
    failConnection(message);
    handlers.onPeerFailed(message);
  };
  pc.onconnectionstatechange = () => {
    debugRealtime("peer-state", pc.connectionState);
    if (pc.connectionState === "failed" || pc.connectionState === "closed") {
      failPeer("WebRTC transcription connection failed");
    }
  };
  pc.oniceconnectionstatechange = () => {
    debugRealtime("ice-state", pc.iceConnectionState);
    if (pc.iceConnectionState === "failed") failPeer("WebRTC transcription ICE connection failed");
  };
  dataChannel.onopen = () => {
    if (connectionSettled) return;
    connectionSettled = true;
    debugRealtime("data-channel-open", {
      ice: String(pc.iceConnectionState),
      peer: String(pc.connectionState),
    });
    resolveConnected?.();
    handlers.onOpen();
  };
  dataChannel.onerror = () => {
    failConnection("WebRTC transcription data channel failed");
    handlers.onChannelFailed("WebRTC transcription data channel failed");
  };
  return connectedPromise;
}

async function waitForConnection(connected: Promise<void>): Promise<void> {
  let connectDeadline: ReturnType<typeof setTimeout> | undefined;
  try {
    await Promise.race([
      connected,
      new Promise<never>((_, reject) => {
        connectDeadline = setTimeout(
          () => reject(new Error("WebRTC transcription connection timed out")),
          CONNECTION_TIMEOUT_MS,
        );
      }),
    ]);
  } finally {
    clearTimeout(connectDeadline);
  }
}

function statsReports(report: unknown): unknown[] {
  if (report && typeof (report as Map<string, unknown>).values === "function") {
    return Array.from((report as Map<string, unknown>).values());
  }
  return report && typeof report === "object" ? Object.values(report) : [];
}

/** The mic's `audioLevel` (0 to 1) from its `media-source` statistics, or null without one. */
async function readMicLevel(pc: Pick<WebRtcPeerConnection, "getStats">): Promise<number | null> {
  if (typeof pc.getStats !== "function") return null;
  let report: unknown;
  try {
    report = await pc.getStats();
  } catch (error) {
    debugRealtime("stats-failed", error instanceof Error ? error.name : typeof error);
    return null;
  }
  for (const entry of statsReports(report)) {
    const stats = entry as { type?: unknown; kind?: unknown; audioLevel?: unknown };
    if (stats.type === "media-source" && stats.kind === "audio" && typeof stats.audioLevel === "number") {
      return stats.audioLevel;
    }
  }
  return null;
}

/** The peer for the mic it is handed; one that cannot be built still frees that mic. */
export function createRealtimePeer(
  webrtc: NativeWebRtc,
  localStream: WebRtcStream,
  handlers: RealtimePeerHandlers,
): RealtimePeer {
  let pc: WebRtcPeerConnection | null = null;
  try {
    pc = new webrtc.RTCPeerConnection({});
    return buildRealtimePeer(webrtc, pc, localStream, handlers);
  } catch (error) {
    closeRealtimeMicrophone(localStream);
    closePeer(pc);
    throw error;
  }
}

function buildRealtimePeer(
  webrtc: NativeWebRtc,
  pc: WebRtcPeerConnection,
  localStream: WebRtcStream,
  handlers: RealtimePeerHandlers,
): RealtimePeer {
  for (const track of localStream.getTracks()) {
    pc.addTrack(track, localStream);
  }
  const dataChannel = pc.createDataChannel("oai-events");
  const remoteAudioTracks = new Set<WebRtcTrack>();
  const addRemoteAudio = (track: WebRtcTrack) => {
    remoteAudioTracks.add(track);
    enableRemoteAudioTrack(track);
  };
  const connected = watchConnection(pc, dataChannel, handlers);

  pc.ontrack = (event: WebRtcTrackEvent) => {
    if (event.track?.kind === "audio") {
      addRemoteAudio(event.track);
      debugRealtime("remote-audio-track", {
        id: event.track.id,
        enabled: event.track.enabled,
        muted: event.track.muted,
        readyState: event.track.readyState,
      });
    }
    for (const stream of event.streams ?? []) {
      for (const track of stream.getAudioTracks?.() ?? []) addRemoteAudio(track);
    }
  };
  dataChannel.onclose = () => debugRealtime("data-channel-close");
  dataChannel.onmessage = (message: { data?: unknown }) => {
    const raw = dataChannelText(message.data);
    if (raw == null) return;
    let event: Record<string, unknown>;
    try {
      event = JSON.parse(raw) as Record<string, unknown>;
    } catch {
      return;
    }
    handlers.onMessage(event);
  };

  return {
    send: (payload) => sendRealtimePayload(dataChannel, payload),
    createOffer: () => createLocalOffer(pc),
    connect: async (token, sessionId, offerSdp, signal, exchange) => {
      const answerSdp = await exchangeRealtimeSdp(token, sessionId, offerSdp, signal, exchange);
      debugRealtime("received-sdp-answer", {
        transport: "server-relayed",
        hasAudio: answerSdp.includes("m=audio"),
        hasData: answerSdp.includes("m=application"),
      });
      await pc.setRemoteDescription(new webrtc.RTCSessionDescription({ type: "answer", sdp: answerSdp }));
      for (const receiver of pc.getReceivers?.() ?? []) {
        if (receiver.track?.kind === "audio") addRemoteAudio(receiver.track);
      }
      await waitForConnection(connected);
    },
    micLevel: () => readMicLevel(pc),
    closeChannel: () => {
      try {
        dataChannel.close();
      } catch {
        /* best-effort */
      }
    },
    close: () => {
      for (const track of remoteAudioTracks) {
        try {
          track.enabled = false;
        } catch {
          /* best-effort */
        }
      }
      remoteAudioTracks.clear();
      stopTracks(localStream);
      closePeer(pc);
      releaseStream(localStream);
    },
  };
}
