import React from "react";
import { act, render } from "@testing-library/react-native";
import { activateKeepAwakeAsync, deactivateKeepAwake } from "expo-keep-awake";

import { transcribeSpeech } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { readAloudSession, startReadAloud } from "@/features/speech/model/readAloudSession";
import { deleteVoiceRecording, startVoiceRecording, type VoiceRecorder } from "@/lib/speech/voiceAudio";
import { useVoiceInput } from "@/features/speech/hooks/useVoiceInput";
import { reportFailure } from "@/lib/sentry";
import { heldAwakeTags } from "@/lib/__tests__/support/screenAwake";

jest.mock("@/lib/api", () => ({ transcribeSpeech: jest.fn() }));
// The recorded path: a build without WebRTC (live takes: useComposerLiveDictation.test.tsx).
jest.mock("@/features/speech/model/liveDictation", () => ({
  isLiveDictationAvailable: () => false,
  startLiveDictation: jest.fn(),
}));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/lib/reportRecoverableError", () => ({ reportRecoverableError: jest.fn() }));
jest.mock("@/lib/permissionOff", () => ({ showPermissionOff: jest.fn() }));
jest.mock("@/lib/speech/voiceAudio", () => ({
  VOICE_MAX_RECORDING_MS: 45_000,
  isVoiceInputAvailable: () => true,
  loadExpoAudio: () => ({}),
  requestVoicePermission: jest.fn(async () => ({ granted: true })),
  startVoiceRecording: jest.fn(),
  deleteVoiceRecording: jest.fn(async () => undefined),
}));

type Deferred<T> = { promise: Promise<T>; resolve: (value: T) => void };
function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

function fakeRecorder() {
  return {
    stop: jest.fn(async () => "file:///rec.m4a"),
    subscribeMetering: jest.fn(() => () => {}),
  } satisfies VoiceRecorder;
}

let voice: ReturnType<typeof useVoiceInput>;
function Probe() {
  const value = useVoiceInput({ token: "tok", onTranscript: jest.fn(), t: (key) => key });
  React.useLayoutEffect(() => { voice = value; });
  return null;
}

const startMock = startVoiceRecording as jest.MockedFunction<typeof startVoiceRecording>;

describe("useVoiceInput microphone ownership", () => {
  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
  });
  afterEach(() => {
    jest.clearAllTimers();
    jest.useRealTimers();
  });

  it("stops a recorder that finishes starting after the screen has gone", async () => {
    const pending = deferred<VoiceRecorder | null>();
    startMock.mockReturnValueOnce(pending.promise);
    const view = await render(<Probe />);
    let started!: Promise<boolean>;
    await act(async () => { started = voice.startRecording(); });
    await view.unmount();

    const recorder = fakeRecorder();
    await act(async () => { pending.resolve(recorder); });
    expect(await started).toBe(false);
    // Nobody is left to stop it: the mic must not keep recording.
    expect(recorder.stop).toHaveBeenCalledTimes(1);
    await act(async () => { jest.advanceTimersByTime(60_000); });
    expect(transcribeSpeech).not.toHaveBeenCalled();
  });

  it("stops a recorder that finishes starting after the user cancelled", async () => {
    const pending = deferred<VoiceRecorder | null>();
    startMock.mockReturnValueOnce(pending.promise);
    await render(<Probe />);
    let started!: Promise<boolean>;
    await act(async () => { started = voice.startRecording(); });
    await act(async () => { voice.cancelVoiceInput(); });

    const recorder = fakeRecorder();
    await act(async () => { pending.resolve(recorder); });
    expect(await started).toBe(false);
    expect(recorder.stop).toHaveBeenCalledTimes(1);
    expect(voice.voiceRecording).toBe(false);
  });

  it("opens one recorder for a double tap on the mic", async () => {
    const pending = deferred<VoiceRecorder | null>();
    startMock.mockReturnValueOnce(pending.promise);
    await render(<Probe />);
    let first!: Promise<boolean>;
    let second!: Promise<boolean>;
    await act(async () => {
      first = voice.startRecording();
      second = voice.startRecording();
    });
    const recorder = fakeRecorder();
    await act(async () => { pending.resolve(recorder); });
    expect(await first).toBe(true);
    expect(await second).toBe(false);
    expect(startMock).toHaveBeenCalledTimes(1);
    expect(voice.voiceRecording).toBe(true);
  });

  it("stops the recording it owns on unmount, and deletes it", async () => {
    const recorder = fakeRecorder();
    startMock.mockResolvedValueOnce(recorder);
    const view = await render(<Probe />);
    await act(async () => { await voice.startRecording(); });
    expect(voice.voiceRecording).toBe(true);
    await view.unmount();
    expect(recorder.stop).toHaveBeenCalledTimes(1);
    await act(async () => {});
    expect(deleteVoiceRecording).toHaveBeenCalledWith("file:///rec.m4a");
  });

  // Dictation took down Recall's own voice reading a reply as the user's message.
  it("stops a reply read aloud before the mic opens", async () => {
    const stopReading = jest.fn();
    startReadAloud("message-1", stopReading);
    startMock.mockResolvedValueOnce(fakeRecorder());
    await render(<Probe />);
    await act(async () => { await voice.startRecording(); });

    expect(stopReading).toHaveBeenCalledTimes(1);
    expect(readAloudSession.get()).toBeNull();
    expect(stopReading.mock.invocationCallOrder[0]).toBeLessThan(startMock.mock.invocationCallOrder[0]!);
  });

  // The user saw "could not start"; nothing told us it happened, or on which phones.
  it("reports a mic that would not start, and a recording lost at its stop", async () => {
    const refused = new Error("AVAudioSession busy");
    startMock.mockRejectedValueOnce(refused);
    await render(<Probe />);
    await act(async () => { expect(await voice.startRecording()).toBe(false); });
    expect(reportFailure).toHaveBeenCalledWith("dictation", refused);

    const lost = new Error("no file");
    startMock.mockResolvedValueOnce({ ...fakeRecorder(), stop: jest.fn(async () => { throw lost; }) });
    await act(async () => { await voice.startRecording(); });
    await act(async () => { voice.cancelVoiceInput(); });
    expect(reportFailure).toHaveBeenCalledWith("dictation", lost);
  });

  it("deletes a recording the user cancelled (LEAK-04)", async () => {
    startMock.mockResolvedValueOnce(fakeRecorder());
    await render(<Probe />);
    await act(async () => { await voice.startRecording(); });
    await act(async () => { voice.cancelVoiceInput(); });
    expect(deleteVoiceRecording).toHaveBeenCalledWith("file:///rec.m4a");
    expect(transcribeSpeech).not.toHaveBeenCalled();
  });
});

describe("useVoiceInput permission and transcription errors (F8.2)", () => {
  const { reportRecoverableError } = jest.requireMock("@/lib/reportRecoverableError") as {
    reportRecoverableError: jest.Mock;
  };
  const { showPermissionOff } = jest.requireMock("@/lib/permissionOff") as { showPermissionOff: jest.Mock };
  const { requestVoicePermission } = jest.requireMock("@/lib/speech/voiceAudio") as {
    requestVoicePermission: jest.Mock;
  };

  beforeEach(() => {
    jest.clearAllMocks();
  });
  afterEach(() => {
    jest.clearAllMocks();
  });

  /** A recorder that heard speech, so finishing it sends the file to transcribe. */
  function speakingRecorder() {
    return {
      stop: jest.fn(async () => "file:///rec.m4a"),
      subscribeMetering: jest.fn((listener: (level: number) => void) => {
        listener(0.9);
        listener(0.9);
        return () => {};
      }),
    } satisfies VoiceRecorder;
  }

  async function transcribeFailingWith(error: Error) {
    startMock.mockResolvedValueOnce(speakingRecorder());
    (transcribeSpeech as jest.Mock).mockRejectedValueOnce(error);
    await render(<Probe />);
    await act(async () => { await voice.startRecording(); });
    await act(async () => { await voice.finishRecording(); });
  }

  it.each([
    ["transcribed", () => (transcribeSpeech as jest.Mock).mockResolvedValueOnce("hello")],
    ["refused", () => (transcribeSpeech as jest.Mock).mockRejectedValueOnce(new Error("server error"))],
  ])("deletes the recording once it was %s (LEAK-04)", async (_outcome, arrange) => {
    arrange();
    startMock.mockResolvedValueOnce(speakingRecorder());
    await render(<Probe />);
    await act(async () => { await voice.startRecording(); });
    await act(async () => { await voice.finishRecording(); });
    expect(transcribeSpeech).toHaveBeenCalledWith("tok", "file:///rec.m4a", expect.anything(), null);
    expect(deleteVoiceRecording).toHaveBeenCalledWith("file:///rec.m4a");
  });

  it("says the microphone is off, and Allow asks the phone again where it still may", async () => {
    requestVoicePermission.mockResolvedValueOnce({ granted: false, canAskAgain: true });
    await render(<Probe />);
    let started!: boolean;
    await act(async () => { started = await voice.startRecording(); });

    expect(started).toBe(false);
    expect(showPermissionOff).toHaveBeenCalledWith(null, "microphone", expect.any(Function));
    expect(startMock).not.toHaveBeenCalled();
    const asked = requestVoicePermission.mock.calls.length;
    await act(async () => showPermissionOff.mock.calls.at(-1)?.[2]());
    expect(requestVoicePermission).toHaveBeenCalledTimes(asked + 1);
  });

  it("offers Settings and opens no recorder when access was refused before", async () => {
    requestVoicePermission.mockResolvedValueOnce({ granted: false, canAskAgain: false });
    await render(<Probe />);
    let started!: boolean;
    await act(async () => { started = await voice.startRecording(); });

    expect(started).toBe(false);
    expect(showPermissionOff).toHaveBeenLastCalledWith(null, "microphone", null);
    expect(startMock).not.toHaveBeenCalled();
    expect(voice.voiceRecording).toBe(false);
  });

  it("says the network failed when the upload could not reach the server", async () => {
    await transcribeFailingWith(new Error("Network request failed"));
    expect(reportRecoverableError).toHaveBeenCalledWith(null, "chat.voice_network_failed");
    expect(voice.voiceTranscribing).toBe(false);
  });

  it("says transcription failed for a server error", async () => {
    await transcribeFailingWith(Object.assign(new Error("Internal error"), { status: 500 }));
    expect(reportRecoverableError).toHaveBeenCalledWith(null, "chat.voice_transcribe_failed");
  });

  it("says it heard nothing when the server found no words", async () => {
    await transcribeFailingWith(new Error("transcribe_empty"));
    expect(reportRecoverableError).toHaveBeenCalledWith(null, "chat.voice_transcribe_empty");
  });
});

describe("useVoiceInput plan refusal", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  // Every 403 opened the plans: an account that had not agreed to outside AI services was
  // offered an upgrade on top of the consent step the API client opens.
  it.each([
    [{ code: "not_in_plan", message: "Voice input isn't part of your plan." }, 1],
    [{ code: "consent_required", message: "Agree to how Raylem uses outside AI services to continue." }, 0],
  ])("opens the plans only when voice input is not in the plan: %j", async (detail, paywalls) => {
    const { reportRecoverableError } = jest.requireMock("@/lib/reportRecoverableError") as {
      reportRecoverableError: jest.Mock;
    };
    const onPlanRequired = jest.fn();
    let planVoice!: ReturnType<typeof useVoiceInput>;
    function PlanProbe() {
      const value = useVoiceInput({
        token: "tok",
        onTranscript: jest.fn(),
        onPlanRequired,
        t: (key) => key,
      });
      React.useLayoutEffect(() => { planVoice = value; });
      return null;
    }
    const recorder = {
      stop: jest.fn(async () => "file:///rec.m4a"),
      subscribeMetering: jest.fn((listener: (level: number) => void) => {
        listener(0.9);
        listener(0.9);
        listener(0.9);
        return () => {};
      }),
    } satisfies VoiceRecorder;
    startMock.mockResolvedValueOnce(recorder);
    (transcribeSpeech as jest.Mock).mockRejectedValueOnce(new ApiRequestError(403, JSON.stringify({ detail })));
    await render(<PlanProbe />);
    await act(async () => { await planVoice.startRecording(); });
    await act(async () => { await planVoice.finishRecording(); });
    expect(onPlanRequired).toHaveBeenCalledTimes(paywalls);
    expect(reportRecoverableError).not.toHaveBeenCalled();
  });
});

/**
 * A 45 s take was cut off when auto-lock took the app off the screen (review H4, 2026-11-27).
 * The recorded clip here (Expo Go); the live take, which builds with WebRTC use, is held in
 * useComposerLiveDictation.test.tsx.
 */
describe("useVoiceInput keeps the screen on", () => {
  const dictationTags = () => heldAwakeTags("dictation:");
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it("holds the screen on while the mic records, and lets it sleep once the take is done", async () => {
    startMock.mockResolvedValueOnce(fakeRecorder());
    const view = await render(<Probe />);
    expect(dictationTags()).toEqual([]);
    await act(async () => { await voice.startRecording(); });
    expect(dictationTags()).toHaveLength(1);
    const [tag] = dictationTags();
    expect(activateKeepAwakeAsync).toHaveBeenCalledWith(tag);

    // Heard nothing: the take ends with no upload.
    await act(async () => { await voice.finishRecording(); });
    expect(voice.voiceRecording).toBe(false);
    expect(deactivateKeepAwake).toHaveBeenCalledWith(tag);
    expect(dictationTags()).toEqual([]);
    await view.unmount();
  });

  it("lets the screen sleep on a cancel", async () => {
    startMock.mockResolvedValueOnce(fakeRecorder());
    const view = await render(<Probe />);
    await act(async () => { await voice.startRecording(); });
    expect(dictationTags()).toHaveLength(1);
    await act(async () => { voice.cancelVoiceInput(); });
    expect(dictationTags()).toEqual([]);
    await view.unmount();
  });

  it("lets the screen sleep when the chat screen goes mid-take", async () => {
    startMock.mockResolvedValueOnce(fakeRecorder());
    const view = await render(<Probe />);
    await act(async () => { await voice.startRecording(); });
    const [tag] = dictationTags();
    await view.unmount();
    expect(deactivateKeepAwake).toHaveBeenCalledWith(tag);
    expect(dictationTags()).toEqual([]);
  });
});

// Audit of 2026-12-20: a take went on in the background; on Android the mic heard silence
// until the 45 s limit, and that silence was transcribed and counted.
describe("useVoiceInput when the app leaves the screen", () => {
  const { AppState } = jest.requireActual("react-native") as typeof import("react-native");
  const { requestVoicePermission } = jest.requireMock("@/lib/speech/voiceAudio") as {
    requestVoicePermission: jest.Mock;
  };
  const { reportRecoverableError } = jest.requireMock("@/lib/reportRecoverableError") as {
    reportRecoverableError: jest.Mock;
  };
  let emit: (state: string) => void;

  beforeEach(() => {
    jest.clearAllMocks();
    jest.spyOn(AppState, "addEventListener").mockImplementation(((_type: string, handler: (state: string) => void) => {
      emit = handler;
      return { remove: jest.fn() };
    }) as never);
  });
  afterEach(() => jest.restoreAllMocks());

  function speakingRecorder() {
    return {
      stop: jest.fn(async () => "file:///rec.m4a"),
      subscribeMetering: jest.fn((listener: (level: number) => void) => {
        listener(0.9);
        listener(0.9);
        return () => {};
      }),
    } satisfies VoiceRecorder;
  }

  it("finishes the take once, keeping what was said", async () => {
    const recorder = speakingRecorder();
    startMock.mockResolvedValueOnce(recorder);
    (transcribeSpeech as jest.Mock).mockResolvedValueOnce("hello");
    await render(<Probe />);
    await act(async () => { await voice.startRecording(); });
    await act(async () => { emit("background"); });
    await act(async () => { emit("active"); emit("background"); });
    expect(recorder.stop).toHaveBeenCalledTimes(1);
    expect(transcribeSpeech).toHaveBeenCalledTimes(1);
    expect(voice.voiceRecording).toBe(false);
  });

  it("does not abort a start whose permission prompt sent the app away", async () => {
    const permission = deferred<{ granted: boolean }>();
    requestVoicePermission.mockReturnValueOnce(permission.promise);
    const recorder = speakingRecorder();
    startMock.mockResolvedValueOnce(recorder);
    await render(<Probe />);
    let started!: Promise<boolean>;
    await act(async () => { started = voice.startRecording(); });
    await act(async () => { emit("background"); emit("active"); });
    await act(async () => { permission.resolve({ granted: true }); });
    expect(await started).toBe(true);
    expect(voice.voiceRecording).toBe(true);
    expect(voice.voiceTranscribing).toBe(false);
    expect(recorder.stop).not.toHaveBeenCalled();
    // No take had begun: nothing to finish, and no "heard nothing" to say.
    expect(reportRecoverableError).not.toHaveBeenCalled();
  });

  it("ends a take whose start lands after the app left", async () => {
    const recorder = speakingRecorder();
    const start = deferred<VoiceRecorder>();
    startMock.mockReturnValueOnce(start.promise);
    (transcribeSpeech as jest.Mock).mockResolvedValueOnce("hi");
    await render(<Probe />);
    let started!: Promise<boolean>;
    await act(async () => { started = voice.startRecording(); });
    const was = AppState.currentState;
    Object.defineProperty(AppState, "currentState", { value: "background", configurable: true, writable: true });
    await act(async () => { emit("background"); });
    await act(async () => { start.resolve(recorder); await started; });
    expect(recorder.stop).toHaveBeenCalledTimes(1);
    expect(transcribeSpeech).toHaveBeenCalledTimes(1);
    Object.defineProperty(AppState, "currentState", { value: was, configurable: true, writable: true });
  });

  it.each(["active", "inactive"])("goes on recording on %p", async (state) => {
    const recorder = speakingRecorder();
    startMock.mockResolvedValueOnce(recorder);
    await render(<Probe />);
    await act(async () => { await voice.startRecording(); });
    await act(async () => { emit(state); });
    expect(voice.voiceRecording).toBe(true);
    expect(recorder.stop).not.toHaveBeenCalled();
  });
});
