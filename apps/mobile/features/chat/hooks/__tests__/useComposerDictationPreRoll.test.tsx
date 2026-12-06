import React, { useLayoutEffect } from "react";
import { NativeModules, Text } from "react-native";
import { act, render, waitFor } from "@testing-library/react-native";
import * as webrtc from "react-native-webrtc";

import { useComposerDictation } from "@/features/chat/hooks/useComposerDictation";
import { speechApi } from "@/features/speech/api";
import { transcribeSpeech, type User } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { markMicClosed, markMicOpen } from "@/features/speech/model/openMics";
import { deleteVoiceRecording, preparePlaybackAudioMode, startVoiceRecording } from "@/lib/speech/voiceAudio";

// Owner, 2026-12-05: no "Starting…", and nothing said while the live call connects is lost.
// The composer records from the tap; the call opens beside it with its mic muted and takes the
// mic at a pause once it is up. The recording is transcribed under the take, and its words go
// before the call's in the draft. A call that never comes up leaves the recording as the take.

jest.mock("react-native-reanimated", () => {
  const { View } = jest.requireActual("react-native");
  return {
    __esModule: true,
    default: { View },
    useSharedValue: (init: number) => {
      const { useState } = jest.requireActual("react");
      const [shared] = useState(() => {
        const value = { value: init, set: (next: number) => { value.value = next; } };
        return value;
      });
      return shared;
    },
  };
});
// A phone: live dictation is off on the iOS Simulator (and in a build without ExpoDevice).
jest.mock("expo-modules-core", () => ({
  requireOptionalNativeModule: (name: string) => (name === "ExpoDevice" ? { isDevice: true } : null),
}));
jest.mock("@/lib/api", () => ({ transcribeSpeech: jest.fn() }));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/contexts/AuthContext", () => ({ useAuthOptional: () => ({ profileValidated: true }) }));
jest.mock("@/lib/reportRecoverableError", () => ({ reportRecoverableError: jest.fn() }));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));
jest.mock("@/ui/overlay/dialogs", () => ({ offerSettings: jest.fn(async () => false) }));
jest.mock("@/lib/speech/voiceAudio", () => ({
  VOICE_MAX_RECORDING_MS: 45_000,
  isVoiceInputAvailable: () => true,
  loadExpoAudio: () => ({}),
  requestVoicePermission: jest.fn(async () => ({ granted: true })),
  startVoiceRecording: jest.fn(),
  deleteVoiceRecording: jest.fn(async () => undefined),
  preparePlaybackAudioMode: jest.fn(async () => undefined),
  yieldMicToWebRtc: jest.fn(async () => undefined),
  meteringLevel: () => 0.12,
}));
jest.mock("@/features/speech/api", () => ({
  speechApi: {
    createDictationSession: jest.fn(),
    connectDictationSession: jest.fn(),
    endDictationSession: jest.fn(async () => undefined),
  },
  speechLanguageHint: () => "en",
}));
jest.mock("react-native-webrtc", () => ({
  mediaDevices: { getUserMedia: jest.fn() },
  RTCPeerConnection: jest.fn(),
  RTCSessionDescription: jest.fn((value) => value),
}));

type Channel = {
  readyState: string;
  send: jest.Mock;
  close: jest.Mock;
  onopen?: () => void;
  onmessage?: (message: { data: unknown }) => void;
};
type Deferred<T> = { promise: Promise<T>; resolve: (value: T) => void; reject: (error: unknown) => void };

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((done, fail) => {
    resolve = done;
    reject = fail;
  });
  return { promise, resolve, reject };
}

const proUser = { plan: "pro", features: ["speech_transcription"] } as unknown as User;
const SESSION = { call_id: "dict-1", expires_at: 1, model: "gpt-live-transcribe", max_duration_seconds: 45 };
const LOUD = 0.9;
const QUIET = 0.15;

/** Every on and off of the call's mic, in order. */
let micLog: boolean[] = [];
const track = {
  kind: "audio",
  stop: jest.fn(),
  get enabled(): boolean {
    return micLog.at(-1) ?? true;
  },
  set enabled(on: boolean) {
    micLog.push(on);
  },
};
let channel: Channel;
let input = "";
const setInput = jest.fn((next: string | ((prev: string) => string)) => {
  input = typeof next === "function" ? next(input) : next;
});
/** The composer's committed draft, as ChatScreen's draft context holds it. */
const draftRef = { get current() { return input; } };
/** The chat's send: Send tapped during a take. */
const sendDraft = jest.fn();
let current: ReturnType<typeof useComposerDictation>;

/** The tap's recorder: it reports `levels` at once (speech, then a pause), and `level` more. */
function tapRecorder(levels: number[] = [LOUD, LOUD, QUIET]) {
  let listener: ((level: number, db?: number) => void) | null = null;
  return {
    stop: jest.fn(async (_options?: { keepAudioMode?: boolean }) => "file:///tap.m4a"),
    subscribeMetering: jest.fn((next: (level: number, db?: number) => void) => {
      listener = next;
      for (const level of levels) next(level, -20);
      return () => { listener = null; };
    }),
    level: (level: number) => listener?.(level, -20),
  };
}
let recorder: ReturnType<typeof tapRecorder>;

function Probe() {
  const dictation = useComposerDictation({
    token: "tok",
    user: proUser,
    routeChatId: "chat-1",
    setInput,
    inputRef: draftRef,
    sendDraft,
    openUpgrade: jest.fn(),
    t: (key) => key,
  });
  useLayoutEffect(() => { current = dictation; });
  return <Text>{dictation.voiceRecording ? "recording" : "field"}</Text>;
}

const emit = async (event: object) => {
  await act(async () => { channel.onmessage?.({ data: JSON.stringify(event) }); });
};
const completed = (item: string, transcript: string) =>
  emit({ type: "conversation.item.input_audio_transcription.completed", item_id: item, transcript });
const sent = () => channel.send.mock.calls.map(([value]) => JSON.parse(value as string));
const handedOff = () => waitFor(() => expect(micLog).toEqual([false, true]));
const stop = async () => {
  await act(async () => { current.toggleVoiceInput(); });
};

async function startTake() {
  await render(<Probe />);
  await act(async () => { current.toggleVoiceInput(null); });
}

/** The call's last stretch: committed at the stop, then its final text. */
async function callSays(text: string) {
  await waitFor(() => expect(sent()).toContainEqual({ type: "input_audio_buffer.commit" }));
  await emit({ type: "input_audio_buffer.committed", item_id: "i1", previous_item_id: null });
  await completed("i1", text);
}

beforeEach(() => {
  jest.clearAllMocks();
  (NativeModules as Record<string, unknown>).WebRTCModule = {};
  (globalThis as unknown as { __DEV__: boolean }).__DEV__ = false;
  input = "";
  micLog = [];
  recorder = tapRecorder();
  (startVoiceRecording as jest.Mock).mockResolvedValue(recorder);
  channel = { readyState: "open", send: jest.fn(), close: jest.fn() };
  (webrtc.mediaDevices.getUserMedia as jest.Mock).mockResolvedValue({
    getAudioTracks: () => [track],
    getTracks: () => [track],
  });
  (webrtc.RTCPeerConnection as unknown as jest.Mock).mockImplementation(() => ({
    addTrack: jest.fn(),
    createDataChannel: () => channel,
    createOffer: async () => ({ sdp: "v=0\nm=audio" }),
    setLocalDescription: async () => undefined,
    setRemoteDescription: async () => { channel.onopen?.(); },
    getReceivers: () => [],
    close: jest.fn(),
  }));
  (speechApi.createDictationSession as jest.Mock).mockResolvedValue(SESSION);
  (speechApi.connectDictationSession as jest.Mock).mockResolvedValue({ sdp: "v=0\nm=audio answer" });
});

afterEach(() => {
  delete (NativeModules as Record<string, unknown>).WebRTCModule;
});

describe("the recording from the tap, then the call", () => {
  it("puts the recording's words before the call's, the recording sent under the take", async () => {
    (transcribeSpeech as jest.Mock).mockResolvedValue("Hello Sam,");
    await startTake();
    await handedOff();
    // The recorder runs on a moment past the handoff, so the seam has no gap, and leaves the
    // audio session in record mode for the call.
    await waitFor(() => expect(recorder.stop).toHaveBeenCalledWith({ keepAudioMode: true }));
    await waitFor(() =>
      expect(transcribeSpeech).toHaveBeenCalledWith("tok", "file:///tap.m4a", expect.anything(), "dict-1"),
    );

    await stop();
    await callSays("see you at noon.");
    await waitFor(() => expect(current.voiceTranscribing).toBe(false));
    expect(input).toBe("Hello Sam, see you at noon.");
    expect(deleteVoiceRecording).toHaveBeenCalledWith("file:///tap.m4a");
    expect(speechApi.endDictationSession).toHaveBeenCalledWith("tok", "dict-1", true);
    // A stop that is not Send leaves the words in the draft, unsent.
    expect(sendDraft).not.toHaveBeenCalled();
  });

  it("keeps that order when the call's words come back before the recording's", async () => {
    const preRoll = deferred<string>();
    (transcribeSpeech as jest.Mock).mockReturnValue(preRoll.promise);
    await startTake();
    await handedOff();
    await waitFor(() => expect(transcribeSpeech).toHaveBeenCalled());

    await stop();
    await callSays("see you at noon.");
    // The call has finished; the take waits for the recording's words.
    expect(current.voiceTranscribing).toBe(true);
    expect(input).toBe("");

    await act(async () => { preRoll.resolve("Hello Sam,"); });
    await waitFor(() => expect(current.voiceTranscribing).toBe(false));
    expect(input).toBe("Hello Sam, see you at noon.");
  });

  it("hands the mic over at a pause, never mid-word", async () => {
    recorder = tapRecorder([LOUD, LOUD]);
    (startVoiceRecording as jest.Mock).mockResolvedValue(recorder);
    (transcribeSpeech as jest.Mock).mockResolvedValue("one two");
    await startTake();
    await waitFor(() => expect(micLog).toEqual([false]));
    // The call is up, but the user is mid-word: the recording keeps the mic.
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 150)); });
    expect(micLog).toEqual([false]);
    expect(recorder.stop).not.toHaveBeenCalled();

    await act(async () => { recorder.level(QUIET); });
    await handedOff();
    await waitFor(() => expect(recorder.stop).toHaveBeenCalledWith({ keepAudioMode: true }));
  });

  it("sends nothing for a recording that heard no speech before the handoff", async () => {
    recorder = tapRecorder([QUIET]);
    (startVoiceRecording as jest.Mock).mockResolvedValue(recorder);
    await startTake();
    await handedOff();
    await waitFor(() => expect(deleteVoiceRecording).toHaveBeenCalledWith("file:///tap.m4a"));

    await stop();
    await callSays("Hi there.");
    await waitFor(() => expect(current.voiceTranscribing).toBe(false));
    expect(input).toBe("Hi there.");
    expect(transcribeSpeech).not.toHaveBeenCalled();
  });

  it("lands the recording's words before what the call heard when the call drops", async () => {
    (transcribeSpeech as jest.Mock).mockResolvedValue("First words");
    await startTake();
    await handedOff();
    await emit({ type: "conversation.item.input_audio_transcription.delta", item_id: "i1", delta: " and then" });
    const pc = (webrtc.RTCPeerConnection as unknown as jest.Mock).mock.results[0].value as {
      connectionState?: string;
      onconnectionstatechange?: () => void;
    };
    await act(async () => {
      pc.connectionState = "failed";
      pc.onconnectionstatechange?.();
    });
    await waitFor(() => expect(input).toBe("First words and then"));
  });

  it("puts the audio session back to playback once the call has let the mic go", async () => {
    (transcribeSpeech as jest.Mock).mockResolvedValue("Hello");
    await startTake();
    await handedOff();
    expect(preparePlaybackAudioMode).not.toHaveBeenCalled();
    await stop();
    await callSays("there.");
    await waitFor(() => expect(preparePlaybackAudioMode).toHaveBeenCalled());
  });

  it("leaves the audio session alone while another call holds a mic (live talk started at once)", async () => {
    (transcribeSpeech as jest.Mock).mockResolvedValue("Hello");
    await startTake();
    await handedOff();
    const liveTalkMic = {};
    markMicOpen(liveTalkMic);
    try {
      await stop();
      await callSays("there.");
      await waitFor(() => expect(input).toBe("Hello there."));
      await act(async () => { await new Promise((resolve) => setTimeout(resolve, 50)); });
      expect(preparePlaybackAudioMode).not.toHaveBeenCalled();
    } finally {
      markMicClosed(liveTalkMic);
    }
  });

  it("says so when the recording's words could not be transcribed, and keeps the call's", async () => {
    (transcribeSpeech as jest.Mock).mockRejectedValue(new Error("Network request failed"));
    await startTake();
    await handedOff();
    await stop();
    await callSays("see you at noon.");
    await waitFor(() => expect(input).toBe("see you at noon."));
    expect(reportRecoverableError).toHaveBeenCalledWith(null, "chat.voice_preroll_failed");
  });
});

describe("a take the call never takes over", () => {
  it.each([
    ["minted, still connecting", () => (speechApi.connectDictationSession as jest.Mock).mockReturnValue(new Promise(() => undefined)), "dict-1"],
    ["not minted yet", () => (speechApi.createDictationSession as jest.Mock).mockReturnValue(new Promise(() => undefined)), null],
  ])("yields a short take's words through the recording alone (%s)", async (_case, arrange, callId) => {
    arrange();
    (transcribeSpeech as jest.Mock).mockResolvedValue("hi");
    await startTake();
    if (callId) await waitFor(() => expect(speechApi.connectDictationSession).toHaveBeenCalled());
    // Tap, "hi", stop: the call is not up yet.
    await stop();
    await waitFor(() => expect(input).toBe("hi"));
    // The clip is the take, and is charged to the take's own voice input when one was minted.
    expect(transcribeSpeech).toHaveBeenCalledWith("tok", "file:///tap.m4a", expect.anything(), callId);
    expect(recorder.stop).toHaveBeenCalledWith();
    expect(micLog.filter(Boolean)).toEqual([]);
    // The minted take keeps its voice input for the clip: no refund to race the clip's claim.
    if (callId) {
      await waitFor(() => expect(speechApi.endDictationSession).toHaveBeenCalledWith("tok", callId, true));
    }
  });

  it("gives back a take minted after the stop: its clip paid for itself", async () => {
    let mint: (session: typeof SESSION) => void = () => undefined;
    (speechApi.createDictationSession as jest.Mock).mockReturnValue(
      new Promise((resolve) => {
        mint = resolve;
      }),
    );
    (transcribeSpeech as jest.Mock).mockResolvedValue("yes");
    await startTake();
    await waitFor(() => expect(speechApi.createDictationSession).toHaveBeenCalled());
    await stop();
    await waitFor(() => expect(input).toBe("yes"));
    expect(transcribeSpeech).toHaveBeenCalledWith("tok", "file:///tap.m4a", expect.anything(), null);
    await act(async () => mint(SESSION));
    // Two voice inputs for one take otherwise: the clip reserved its own.
    await waitFor(() => expect(speechApi.endDictationSession).toHaveBeenCalledWith("tok", "dict-1", false));
  });

  it("goes on as the recording when the call cannot be made, losing nothing said", async () => {
    (speechApi.connectDictationSession as jest.Mock).mockRejectedValue(
      new ApiRequestError(502, JSON.stringify({ detail: { code: "upstream_failed", message: "x" } })),
    );
    (transcribeSpeech as jest.Mock).mockResolvedValue("every word from the tap");
    await startTake();
    await waitFor(() => expect(speechApi.endDictationSession).toHaveBeenCalledWith("tok", "dict-1", false));
    expect(current.voiceRecording).toBe(true);
    expect(recorder.stop).not.toHaveBeenCalled();

    await stop();
    await waitFor(() => expect(input).toBe("every word from the tap"));
    expect(transcribeSpeech).toHaveBeenCalledWith("tok", "file:///tap.m4a", expect.anything(), "dict-1");
  });

  it("goes on as the recording when the call drops before it takes the mic", async () => {
    recorder = tapRecorder([LOUD, LOUD]);
    (startVoiceRecording as jest.Mock).mockResolvedValue(recorder);
    (transcribeSpeech as jest.Mock).mockResolvedValue("still all here");
    await startTake();
    await waitFor(() => expect(micLog).toEqual([false]));
    const pc = (webrtc.RTCPeerConnection as unknown as jest.Mock).mock.results[0].value as {
      connectionState?: string;
      onconnectionstatechange?: () => void;
    };
    await act(async () => {
      pc.connectionState = "failed";
      pc.onconnectionstatechange?.();
    });
    await act(async () => { recorder.level(QUIET); });
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 120)); });
    // The dead call never took the mic; the recording runs on.
    expect(micLog.filter(Boolean)).toEqual([]);
    expect(current.voiceRecording).toBe(true);

    await stop();
    await waitFor(() => expect(input).toBe("still all here"));
    expect(transcribeSpeech).toHaveBeenCalledWith("tok", "file:///tap.m4a", expect.anything(), "dict-1");
  });

  it("drops everything on a cancel while the call connects: nothing sent, the take given back", async () => {
    const mint = deferred<typeof SESSION>();
    (speechApi.createDictationSession as jest.Mock).mockReturnValue(mint.promise);
    input = "draft";
    await startTake();
    await waitFor(() => expect(speechApi.createDictationSession).toHaveBeenCalled());

    await act(async () => { current.cancelVoiceInput(); });
    expect(current.voiceRecording).toBe(false);
    await waitFor(() => expect(deleteVoiceRecording).toHaveBeenCalledWith("file:///tap.m4a"));

    // The mint answers after the cancel: that take is ended, its voice input given back.
    await act(async () => { mint.resolve(SESSION); });
    await waitFor(() => expect(speechApi.endDictationSession).toHaveBeenCalledWith("tok", "dict-1", false));
    expect(speechApi.connectDictationSession).not.toHaveBeenCalled();
    expect(transcribeSpeech).not.toHaveBeenCalled();
    expect(input).toBe("draft");
    expect(reportRecoverableError).not.toHaveBeenCalled();
  });
});

// Owner, 2026-12-05: Send stands in the stop's place. It ends the take and sends the draft with
// the take's words once they land: the recording's, then the call's, once.
describe("Send during the take", () => {
  /** Send, not awaited: the take ends while the test speaks the call's last words. */
  const tapSend = async () => {
    await act(async () => { void current.sendVoiceTake(); });
  };

  it("sends the recording's words and the call's once, in order, after the draft", async () => {
    input = "Typed first";
    (transcribeSpeech as jest.Mock).mockResolvedValue("Hello Sam,");
    await startTake();
    await handedOff();
    await waitFor(() => expect(transcribeSpeech).toHaveBeenCalled());

    await tapSend();
    expect(current.voiceRecording).toBe(false);
    expect(current.voiceTranscribing).toBe(true);
    expect(sendDraft).not.toHaveBeenCalled();
    await callSays("see you at noon.");
    await waitFor(() => expect(sendDraft).toHaveBeenCalledTimes(1));
    expect(sendDraft).toHaveBeenCalledWith("Typed first Hello Sam, see you at noon.");
    // The draft holds the same words, for a send the chat refuses (offline, the day's limit).
    expect(input).toBe("Typed first Hello Sam, see you at noon.");
    await waitFor(() => expect(current.voiceTranscribing).toBe(false));
  });

  it("sends once for a double tap", async () => {
    (transcribeSpeech as jest.Mock).mockResolvedValue("Hello");
    await startTake();
    await handedOff();
    await act(async () => {
      void current.sendVoiceTake();
      void current.sendVoiceTake(); // before the bar re-renders
    });
    await tapSend(); // while the words land
    await callSays("there.");
    await waitFor(() => expect(current.voiceTranscribing).toBe(false));
    expect(sendDraft).toHaveBeenCalledTimes(1);
    expect(sendDraft).toHaveBeenCalledWith("Hello there.");
    expect(sent().filter((event) => event.type === "input_audio_buffer.commit")).toHaveLength(1);
  });

  it("sends nothing, and leaves the draft, when the take heard nothing", async () => {
    input = "draft";
    recorder = tapRecorder([QUIET]);
    (startVoiceRecording as jest.Mock).mockResolvedValue(recorder);
    await startTake();
    await handedOff();
    await tapSend();
    await waitFor(() => expect(sent()).toContainEqual({ type: "input_audio_buffer.commit" }));
    await emit({ type: "error", error: { code: "input_audio_buffer_commit_empty" } });
    await waitFor(() => expect(current.voiceTranscribing).toBe(false));
    expect(sendDraft).not.toHaveBeenCalled();
    expect(input).toBe("draft");
    expect(reportRecoverableError).toHaveBeenCalledWith(null, "chat.voice_transcribe_empty");
  });

  it("sends a short take's clip when the call was not up yet", async () => {
    (speechApi.createDictationSession as jest.Mock).mockReturnValue(new Promise(() => undefined));
    (transcribeSpeech as jest.Mock).mockResolvedValue("hi");
    await startTake();
    await tapSend();
    await waitFor(() => expect(sendDraft).toHaveBeenCalledWith("hi"));
    expect(sendDraft).toHaveBeenCalledTimes(1);
    expect(transcribeSpeech).toHaveBeenCalledWith("tok", "file:///tap.m4a", expect.anything(), null);
  });

  it("sends nothing when the clip's transcription fails, and says why", async () => {
    (speechApi.createDictationSession as jest.Mock).mockReturnValue(new Promise(() => undefined));
    (transcribeSpeech as jest.Mock).mockRejectedValue(
      new ApiRequestError(429, JSON.stringify({ detail: { code: "daily_limit", message: "x" } })),
    );
    input = "draft";
    await startTake();
    await tapSend();
    await waitFor(() => expect(current.voiceTranscribing).toBe(false));
    expect(sendDraft).not.toHaveBeenCalled();
    expect(input).toBe("draft");
    expect(reportRecoverableError).toHaveBeenCalledWith(null, "chat.voice_daily_limit");

    // The next take, ended by its stop, lands in the draft unsent: the failed Send left no mark.
    (transcribeSpeech as jest.Mock).mockResolvedValue("again");
    await act(async () => { current.toggleVoiceInput(null); });
    await stop();
    await waitFor(() => expect(input).toBe("draft again"));
    expect(sendDraft).not.toHaveBeenCalled();
  });

  // The start of the message was lost: the user is asked to check it, so it waits in the draft.
  it("lands a take whose recording's words were lost in the draft, unsent", async () => {
    (transcribeSpeech as jest.Mock).mockRejectedValue(new Error("Network request failed"));
    input = "Typed first";
    await startTake();
    await handedOff();
    await tapSend();
    await callSays("see you at noon.");
    await waitFor(() => expect(input).toBe("Typed first see you at noon."));
    expect(reportRecoverableError).toHaveBeenCalledWith(null, "chat.voice_preroll_failed");
    expect(sendDraft).not.toHaveBeenCalled();
  });

  it("lands a take unsent, and warns, when the recording that heard speech left no file", async () => {
    recorder.stop.mockResolvedValue(null as unknown as string);
    await startTake();
    await handedOff();
    await tapSend();
    await callSays("see you at noon.");
    await waitFor(() => expect(input).toBe("see you at noon."));
    expect(reportRecoverableError).toHaveBeenCalledWith(null, "chat.voice_preroll_failed");
    expect(sendDraft).not.toHaveBeenCalled();
    expect(transcribeSpeech).not.toHaveBeenCalled();
  });

  it("sends nothing for a take cancelled while its words land", async () => {
    (transcribeSpeech as jest.Mock).mockResolvedValue("Hello");
    await startTake();
    await handedOff();
    await tapSend();
    await act(async () => { current.cancelVoiceInput(); });
    await completed("i1", "there.");
    expect(sendDraft).not.toHaveBeenCalled();
    expect(input).toBe("");
  });
});
