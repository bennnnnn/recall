import type { SharedValue } from "react-native-reanimated";
import React, { useLayoutEffect } from "react";
import { NativeModules, Text } from "react-native";
import { act, render, screen, waitFor } from "@testing-library/react-native";
import * as webrtc from "react-native-webrtc";

import { useComposerDictation } from "@/features/chat/hooks/useComposerDictation";
import { speechApi } from "@/features/speech/api";
import { VoiceComposerWaveform } from "@/features/speech/components/VoiceComposerWaveform";
import { transcribeSpeech, type User } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { reportFailure } from "@/lib/sentry";
import { heldAwakeTags } from "@/lib/__tests__/support/screenAwake";
import { deleteVoiceRecording, startVoiceRecording } from "@/lib/speech/voiceAudio";

// The composer mic on a build with WebRTC: it records from the tap, a live call takes the mic
// once it is up, and the whole take lands in the draft at the stop; the composer's row shows
// the wave, never the words. The call is a fake whose data channel delivers OpenAI's
// transcription events. The recording made while the call connects: useComposerDictationPreRoll.test.tsx.

jest.mock("react-native-reanimated", () => {
  const { View } = jest.requireActual("react-native");
  const linear = (t: number) => t;
  return {
    __esModule: true,
    default: { View },
    Easing: { linear, ease: linear, sin: linear, inOut: () => linear, out: () => linear, in: () => linear, cubic: linear },
    // Stable across renders, as Reanimated's own.
    useSharedValue: (init: number) => {
      const { useState } = jest.requireActual("react");
      const [shared] = useState(() => {
        const value = { value: init, set: (next: number) => { value.value = next; } };
        return value;
      });
      return shared;
    },
    useAnimatedStyle: (fn: () => object) => fn(),
    useAnimatedReaction: () => undefined,
    withTiming: (v: number) => v,
    withRepeat: (v: number) => v,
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
  speechLanguageHint: () => "am",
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

const proUser = { plan: "pro", features: ["speech_transcription"] } as unknown as User;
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
const peerClose = jest.fn();
/** The tap's recorder: it heard nothing before the call took the mic. */
const recorder = { stop: jest.fn(async () => "file:///tap.m4a"), subscribeMetering: jest.fn(() => () => {}) };
let channel: Channel;
let input = "";
const setInput = jest.fn((next: string | ((prev: string) => string)) => {
  input = typeof next === "function" ? next(input) : next;
});
/** The composer's committed draft, as ChatScreen's draft context holds it. */
const draftRef = { get current() { return input; } };
/** The chat's send: Send tapped during a take. */
const sendDraft = jest.fn();
const openUpgrade = jest.fn();
let current: ReturnType<typeof useComposerDictation>;

function Probe({ routeChatId = "chat-1" }: { routeChatId?: string }) {
  const dictation = useComposerDictation({
    token: "tok",
    user: proUser,
    routeChatId,
    setInput,
    inputRef: draftRef,
    sendDraft,
    openUpgrade,
    t: (key) => key,
  });
  useLayoutEffect(() => { current = dictation; });
  const active = dictation.voiceRecording || dictation.voiceTranscribing;
  return active ? (
    <VoiceComposerWaveform
      recording={dictation.voiceRecording}
      transcribing={dictation.voiceTranscribing}
      meterLevel={dictation.voiceMeterLevel as SharedValue<number>}
    />
  ) : (
    <Text>field</Text>
  );
}

const emit = async (event: object) => {
  await act(async () => { channel.onmessage?.({ data: JSON.stringify(event) }); });
};
const delta = (item: string, text: string) =>
  emit({ type: "conversation.item.input_audio_transcription.delta", item_id: item, delta: text });
const completed = (item: string, transcript: string) =>
  emit({ type: "conversation.item.input_audio_transcription.completed", item_id: item, transcript });
const sent = () => channel.send.mock.calls.map(([value]) => JSON.parse(value as string));
const refusal = (status: number, code: string) =>
  new ApiRequestError(status, JSON.stringify({ detail: { code, message: code } }));

/** The call is up and has taken the mic from the tap's recording. */
const handedOff = () => waitFor(() => expect(micLog).toEqual([false, true]));

async function startTake(caret: { start: number; end: number } | null = null) {
  await render(<Probe />);
  await act(async () => { current.toggleVoiceInput(caret); });
}

/** False in "the take's timers", whose fake handoff timers are cleared with the test. */
let realTimers = true;

beforeEach(() => {
  jest.clearAllMocks();
  realTimers = true;
  (NativeModules as Record<string, unknown>).WebRTCModule = {};
  (globalThis as unknown as { __DEV__: boolean }).__DEV__ = false;
  input = "";
  micLog = [];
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
    close: peerClose,
  }));
  (speechApi.createDictationSession as jest.Mock).mockResolvedValue({
    call_id: "dict-1",
    expires_at: 1,
    model: "gpt-live-transcribe",
    max_duration_seconds: 45,
  });
  (speechApi.connectDictationSession as jest.Mock).mockResolvedValue({ sdp: "v=0\nm=audio answer" });
});

afterEach(async () => {
  delete (NativeModules as Record<string, unknown>).WebRTCModule;
  // The tap's recorder stops 100 ms after the call takes the mic, whatever ends the take. A
  // test that ended sooner let that stop land in a later test, after its clearAllMocks (CI on
  // #2857: "the call could not be made" saw a stop it never made). It lands in its own test.
  if (realTimers && micLog.includes(true)) {
    await waitFor(() => expect(recorder.stop).toHaveBeenCalledWith({ keepAudioMode: true }), { timeout: 5_000 });
  }
});

it("lands the whole take in the draft at the caret at the stop, showing the wave and never the words", async () => {
  input = "Dear Sam,Thanks.";
  await startTake({ start: 9, end: 9 });
  await waitFor(() => expect(speechApi.connectDictationSession).toHaveBeenCalled());
  // The offer went through Recall's dictation route; no OpenAI secret is on the phone.
  expect((speechApi.connectDictationSession as jest.Mock).mock.calls[0][1]).toEqual({
    callId: "dict-1",
    sdp: "v=0\nm=audio",
  });
  expect(speechApi.createDictationSession).toHaveBeenCalledWith("tok", { language: "am" });
  expect(current.voiceRecording).toBe(true);
  // The call took the mic, and the tap's recording stopped without leaving record mode.
  await waitFor(() => expect(recorder.stop).toHaveBeenCalledWith({ keepAudioMode: true }));
  expect(micLog).toEqual([false, true]);

  await delta("i1", " see");
  await delta("i1", " you");
  await completed("i1", "See you");
  await delta("i2", " at noon");
  // Owner, 2026-12-05: the words squeezed the wave; the row is the whole wave, listening.
  expect(screen.queryByTestId("voice-live-words")).toBeNull();
  expect(screen.getAllByTestId("voice-waveform-bar")).toHaveLength(36);
  expect(screen.getByLabelText("chat.voice_listening")).toBeOnTheScreen();
  // The draft holds no half-heard words while the take runs (the field is hidden meanwhile).
  expect(input).toBe("Dear Sam,Thanks.");

  // Stop: the rest of the audio is committed, and its final text lands. No upload.
  await act(async () => { current.toggleVoiceInput(); });
  await waitFor(() => expect(sent()).toContainEqual({ type: "input_audio_buffer.commit" }));
  expect(current.voiceTranscribing).toBe(true);
  expect(screen.getByLabelText("chat.voice_transcribing")).toBeOnTheScreen();
  expect(track.enabled).toBe(false);

  await emit({ type: "input_audio_buffer.committed", item_id: "i2", previous_item_id: "i1" });
  await completed("i2", "at noon.");
  await waitFor(() => expect(current.voiceTranscribing).toBe(false));
  expect(input).toBe("Dear Sam, See you at noon. Thanks.");
  expect(speechApi.endDictationSession).toHaveBeenCalledWith("tok", "dict-1", true);
  expect(peerClose).toHaveBeenCalled();
  // The recording heard no speech before the handoff: nothing was uploaded, and it is gone.
  expect(transcribeSpeech).not.toHaveBeenCalled();
  expect(deleteVoiceRecording).toHaveBeenCalledWith("file:///tap.m4a");
  expect(screen.getByText("field")).toBeOnTheScreen();
});

it("follows the draft with the words when the field was not being edited", async () => {
  input = "Typed first";
  await startTake(null);
  await handedOff();
  await delta("i1", " then spoken");
  await act(async () => { current.toggleVoiceInput(); });
  await waitFor(() => expect(sent()).toContainEqual({ type: "input_audio_buffer.commit" }));
  await emit({ type: "input_audio_buffer.committed", item_id: "i1", previous_item_id: null });
  await completed("i1", "then spoken");
  await waitFor(() => expect(current.voiceTranscribing).toBe(false));
  expect(input).toBe("Typed first then spoken");
});

it("listens from the tap while the call connects, never saying it is starting", async () => {
  (speechApi.createDictationSession as jest.Mock).mockReturnValue(new Promise(() => undefined));
  await startTake();
  expect(startVoiceRecording).toHaveBeenCalled();
  expect(current.voiceRecording).toBe(true);
  expect(screen.getByLabelText("chat.voice_listening")).toBeOnTheScreen();
  expect(screen.getAllByTestId("voice-waveform-bar")).toHaveLength(36);
  expect(screen.queryByText(/starting/i)).toBeNull();
  // The call's mic is muted until it takes over: the recording holds what is said meanwhile.
  await waitFor(() => expect(webrtc.mediaDevices.getUserMedia).toHaveBeenCalled());
  expect(track.enabled).toBe(false);
});

it("leaves the draft as it was and says so when nothing was heard", async () => {
  input = "draft";
  await startTake();
  await handedOff();
  await act(async () => { current.toggleVoiceInput(); });
  await waitFor(() => expect(sent()).toContainEqual({ type: "input_audio_buffer.commit" }));
  await emit({ type: "error", error: { code: "input_audio_buffer_commit_empty" } });
  await waitFor(() => expect(current.voiceTranscribing).toBe(false));
  expect(input).toBe("draft");
  expect(reportRecoverableError).toHaveBeenCalledWith(null, "chat.voice_transcribe_empty");
  // The server gives the day's voice input back.
  expect(speechApi.endDictationSession).toHaveBeenCalledWith("tok", "dict-1", false);
});

it("waits for a stretch still being written when the stop has nothing left to commit", async () => {
  await startTake();
  await handedOff();
  await delta("a", " last phrase");
  await act(async () => { current.toggleVoiceInput(); });
  await waitFor(() => expect(sent()).toContainEqual({ type: "input_audio_buffer.commit" }));
  // A server-VAD commit took the audio during the stop's tail.
  await emit({ type: "error", error: { code: "input_audio_buffer_commit_empty" } });
  expect(current.voiceTranscribing).toBe(true);
  await completed("a", "Last phrase.");
  await waitFor(() => expect(current.voiceTranscribing).toBe(false));
  expect(input).toBe("Last phrase.");
});

it("keeps what was heard when the call drops mid-take", async () => {
  await startTake();
  await handedOff();
  await delta("i1", " half a thought");
  const pc = (webrtc.RTCPeerConnection as unknown as jest.Mock).mock.results[0].value as {
    connectionState?: string;
    onconnectionstatechange?: () => void;
  };
  await act(async () => {
    pc.connectionState = "failed";
    pc.onconnectionstatechange?.();
  });
  expect(current.voiceRecording).toBe(false);
  // It lands once the tap's recording (here silent) is accounted for.
  await waitFor(() => expect(input).toBe("half a thought"));
  expect(sendDraft).not.toHaveBeenCalled(); // a dropped call (an incoming call) never sends
  // The words after the drop never came: the user is told to check the draft.
  expect(reportRecoverableError).toHaveBeenCalledWith(null, "chat.voice_words_missing");
  expect(reportFailure).toHaveBeenCalledWith("live_dictation", expect.any(Error));
  expect(speechApi.endDictationSession).toHaveBeenCalledWith("tok", "dict-1", true);
});

it("leaves the draft as it was when the take is cancelled", async () => {
  input = "draft";
  await startTake();
  await handedOff();
  await delta("i1", " never mind");
  await act(async () => { current.cancelVoiceInput(); });
  expect(input).toBe("draft");
  expect(current.voiceRecording).toBe(false);
  expect(speechApi.endDictationSession).toHaveBeenCalledWith("tok", "dict-1", true);
});

it("leaves no half-heard words in the chat the user leaves mid-take", async () => {
  input = "draft for chat one";
  const view = await render(<Probe />);
  await act(async () => { current.toggleVoiceInput(null); });
  await handedOff();
  await delta("i1", " I was thinking we sho");
  // The drawer opens chat two: the take ends, and chat one's draft is what the user typed.
  await view.rerender(<Probe routeChatId="chat-2" />);
  expect(input).toBe("draft for chat one");
  expect(current.voiceRecording).toBe(false);
  await completed("i1", "I was thinking we should go.");
  expect(input).toBe("draft for chat one");
});

// A 45 s take went dark under auto-lock (review H4, 2026-11-27): the live take holds the screen
// on from its first tap, while it connects, through the words landing after the stop.
describe("the live take keeps the screen on", () => {
  const held = () => heldAwakeTags("dictation:");

  it("holds it while the call connects, records and lands its last words, then lets it sleep", async () => {
    let connect!: (value: unknown) => void;
    (speechApi.createDictationSession as jest.Mock).mockReturnValueOnce(
      new Promise((resolve) => { connect = resolve; }),
    );
    await startTake();
    expect(screen.getByLabelText("chat.voice_listening")).toBeOnTheScreen();
    expect(held()).toHaveLength(1);
    const [tag] = held();

    await act(async () => {
      connect({ call_id: "dict-1", expires_at: 1, model: "gpt-live-transcribe", max_duration_seconds: 45 });
    });
    await handedOff();
    await delta("i1", " see you");
    expect(held()).toEqual([tag]);

    await act(async () => { current.toggleVoiceInput(); });
    await waitFor(() => expect(sent()).toContainEqual({ type: "input_audio_buffer.commit" }));
    expect(current.voiceTranscribing).toBe(true);
    expect(held()).toEqual([tag]);

    await emit({ type: "input_audio_buffer.committed", item_id: "i1", previous_item_id: null });
    await completed("i1", "See you.");
    await waitFor(() => expect(current.voiceTranscribing).toBe(false));
    expect(held()).toEqual([]);
  });

  it("lets it sleep when the call drops mid-take", async () => {
    await startTake();
    await handedOff();
    expect(held()).toHaveLength(1);
    const pc = (webrtc.RTCPeerConnection as unknown as jest.Mock).mock.results[0].value as {
      connectionState?: string;
      onconnectionstatechange?: () => void;
    };
    await act(async () => {
      pc.connectionState = "failed";
      pc.onconnectionstatechange?.();
    });
    expect(current.voiceRecording).toBe(false);
    await waitFor(() => expect(held()).toEqual([]));
  });

  it("lets it sleep when the take is cancelled", async () => {
    await startTake();
    await handedOff();
    expect(held()).toHaveLength(1);
    await act(async () => { current.cancelVoiceInput(); });
    expect(held()).toEqual([]);
  });
});

describe("the take's timers", () => {
  const advance = async (ms: number) => {
    await act(async () => { await jest.advanceTimersByTimeAsync(ms); });
  };
  const connected = async () => {
    for (let i = 0; i < 40 && micLog.length < 2; i += 1) {
      await advance(0);
    }
    expect(micLog).toEqual([false, true]);
  };

  beforeEach(() => {
    jest.useFakeTimers();
    realTimers = false;
  });
  afterEach(() => {
    jest.clearAllTimers();
    jest.useRealTimers();
  });

  it("lands the words heard when the stop gets no answer, once the final wait runs out", async () => {
    await startTake();
    await connected();
    await delta("i1", " no answer came");
    await act(async () => { current.toggleVoiceInput(); });
    await advance(200); // the stop's tail
    expect(sent()).toContainEqual({ type: "input_audio_buffer.commit" });
    await advance(2_400);
    expect(current.voiceTranscribing).toBe(true);
    await advance(200); // FINAL_WAIT_MS (2.5 s) has passed
    expect(current.voiceTranscribing).toBe(false);
    expect(input).toBe("no answer came");
    expect(speechApi.endDictationSession).toHaveBeenCalledWith("tok", "dict-1", true);
  });

  // Send, and the stop is never answered: "Meet me" was final, but the stretch after it was still
  // being spoken (no item yet), so the words may be cut. They stay in the draft, unsent, and the
  // user is told (review of #3193).
  it("sends nothing when the stop gets no answer after Send, keeping the words and saying some may be missing", async () => {
    await startTake();
    await connected();
    await completed("i1", "Meet me");
    await emit({ type: "input_audio_buffer.speech_started", item_id: "i2" });
    await act(async () => { void current.sendVoiceTake(); });
    await advance(200); // the stop's tail
    expect(sent()).toContainEqual({ type: "input_audio_buffer.commit" });
    await advance(2_600); // FINAL_WAIT_MS (2.5 s) has passed with no answer
    expect(current.voiceTranscribing).toBe(false);
    expect(input).toBe("Meet me");
    expect(sendDraft).not.toHaveBeenCalled();
    expect(reportRecoverableError).toHaveBeenCalledWith(null, "chat.voice_words_missing");
  });

  it("sends the words once the stop is answered and every stretch is final", async () => {
    await startTake();
    await connected();
    await completed("i1", "Meet me");
    await act(async () => { void current.sendVoiceTake(); });
    await advance(200);
    await emit({ type: "input_audio_buffer.committed", item_id: "i2", previous_item_id: "i1" });
    await completed("i2", "at noon.");
    await advance(0);
    expect(sendDraft).toHaveBeenCalledWith("Meet me at noon.");
    expect(reportRecoverableError).not.toHaveBeenCalledWith(null, "chat.voice_words_missing");
  });

  // The stop is answered, but a stretch's words never came: the take is not whole, so "Meet me
  // at" is never sent as if it were (review of #3193).
  it("sends nothing when the stop is answered but a stretch's words failed, saying some may be missing", async () => {
    await startTake();
    await connected();
    await completed("i1", "Meet me at");
    await act(async () => { void current.sendVoiceTake(); });
    await advance(200);
    await emit({ type: "input_audio_buffer.committed", item_id: "i2", previous_item_id: "i1" });
    await emit({ type: "conversation.item.input_audio_transcription.failed", item_id: "i2", error: { message: "x" } });
    await advance(2_600);
    expect(current.voiceTranscribing).toBe(false);
    expect(input).toBe("Meet me at");
    expect(sendDraft).not.toHaveBeenCalled();
    expect(reportRecoverableError).toHaveBeenCalledWith(null, "chat.voice_words_missing");
  });

  // The most common Send: the user paused before tapping it, so every stretch is final and the
  // server answers the stop with "nothing to commit". That answer is the stop's, and the take
  // goes out (review of #3193).
  it("sends the words when the stop is answered that nothing was left to commit", async () => {
    await startTake();
    await connected();
    await completed("i1", "Meet me");
    await act(async () => { void current.sendVoiceTake(); });
    await advance(200);
    await emit({ type: "error", error: { code: "input_audio_buffer_commit_empty" } });
    await advance(0);
    expect(sendDraft).toHaveBeenCalledWith("Meet me");
    expect(reportRecoverableError).not.toHaveBeenCalledWith(null, "chat.voice_words_missing");
  });

  it("stops the take at its time limit and lands its words", async () => {
    await startTake();
    await connected();
    await delta("i1", " a long thought");
    await advance(44_900);
    expect(current.voiceRecording).toBe(true);
    await advance(100); // VOICE_MAX_RECORDING_MS and the server's 45 s
    expect(current.voiceRecording).toBe(false);
    await advance(200);
    expect(sent()).toContainEqual({ type: "input_audio_buffer.commit" });
    await emit({ type: "input_audio_buffer.committed", item_id: "i1", previous_item_id: null });
    await completed("i1", "A long thought.");
    await advance(0);
    expect(input).toBe("A long thought.");
    expect(speechApi.endDictationSession).toHaveBeenCalledWith("tok", "dict-1", true);
    // Only Send sends: the time limit leaves the words in the draft.
    expect(sendDraft).not.toHaveBeenCalled();
  });

  it("hangs up a take cancelled while its last words land", async () => {
    await startTake();
    await connected();
    await delta("i1", " stop then cancel");
    await act(async () => { current.toggleVoiceInput(); });
    await advance(200);
    expect(current.voiceTranscribing).toBe(true);
    await act(async () => { current.cancelVoiceInput(); });
    // The finishing call is hung up at once, not when its final wait runs out.
    expect(speechApi.endDictationSession).toHaveBeenCalledWith("tok", "dict-1", true);
    await advance(3_000);
    expect(input).toBe("");
  });
});

/** The tap's recording went, sent nowhere: the server refused the take. */
async function expectRecordingDropped() {
  await waitFor(() => expect(current.voiceRecording).toBe(false));
  expect(recorder.stop).toHaveBeenCalled();
  await waitFor(() => expect(deleteVoiceRecording).toHaveBeenCalledWith("file:///tap.m4a"));
  expect(transcribeSpeech).not.toHaveBeenCalled();
}

describe("the recorded fallback", () => {
  it("records the clip in Expo Go, which has no WebRTC", async () => {
    delete (NativeModules as Record<string, unknown>).WebRTCModule;
    await startTake();
    await waitFor(() => expect(startVoiceRecording).toHaveBeenCalled());
    expect(speechApi.createDictationSession).not.toHaveBeenCalled();
  });

  it("records the clip, saying nothing, on a server without live dictation", async () => {
    (speechApi.createDictationSession as jest.Mock).mockRejectedValue(refusal(503, "not_configured"));
    await startTake();
    await waitFor(() => expect(startVoiceRecording).toHaveBeenCalled());
    expect(current.voiceRecording).toBe(true);
    expect(reportFailure).not.toHaveBeenCalled();
    expect(reportRecoverableError).not.toHaveBeenCalled();
  });

  // Voice input off on the server: the clip's upload is refused the same way, so the mint's
  // refusal is said at once rather than after a whole clip was recorded for nothing.
  it("drops the recording and says so when the server has voice input off", async () => {
    (speechApi.createDictationSession as jest.Mock).mockRejectedValue(refusal(404, "not_available"));
    await startTake();
    await waitFor(() => expect(reportRecoverableError).toHaveBeenCalledWith(null, "chat.voice_input_off"));
    await expectRecordingDropped();
    expect(reportFailure).not.toHaveBeenCalled();
  });

  it("records the clip and reports it when the call could not be made", async () => {
    (speechApi.connectDictationSession as jest.Mock).mockRejectedValue(refusal(502, "upstream_failed"));
    await startTake();
    await waitFor(() => expect(startVoiceRecording).toHaveBeenCalled());
    expect(reportFailure).toHaveBeenCalledWith("live_dictation", expect.any(ApiRequestError));
    // The minted session is ended, and its voice input given back.
    await waitFor(() =>
      expect(speechApi.endDictationSession).toHaveBeenCalledWith("tok", "dict-1", false),
    );
    expect(peerClose).toHaveBeenCalled();
    // The recording runs on: it is the take.
    expect(current.voiceRecording).toBe(true);
    expect(recorder.stop).not.toHaveBeenCalled();
  });

  it("records the clip when the connect runs past its deadline", async () => {
    // withDeadline's timeout rejects as an AbortError, which is not the take's own cancel.
    const timedOut = Object.assign(new Error("Request canceled"), { name: "AbortError" });
    (speechApi.connectDictationSession as jest.Mock).mockRejectedValue(timedOut);
    await startTake();
    await waitFor(() => expect(startVoiceRecording).toHaveBeenCalled());
    await waitFor(() => expect(reportFailure).toHaveBeenCalledWith("live_dictation", timedOut));
    expect(current.voiceRecording).toBe(true);
  });

  it("opens the plans, dropping the recording, when the plan has no voice input", async () => {
    (speechApi.createDictationSession as jest.Mock).mockRejectedValue(refusal(403, "not_in_plan"));
    await startTake();
    await waitFor(() => expect(openUpgrade).toHaveBeenCalledWith("voice"));
    await expectRecordingDropped();
  });

  it("says the day's voice input is used, dropping the recording", async () => {
    (speechApi.createDictationSession as jest.Mock).mockRejectedValue(refusal(429, "daily_limit"));
    await startTake();
    await waitFor(() =>
      expect(reportRecoverableError).toHaveBeenCalledWith(null, "chat.voice_daily_limit"),
    );
    await expectRecordingDropped();
  });
});
