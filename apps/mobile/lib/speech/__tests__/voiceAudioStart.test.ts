import { startVoiceRecording } from "@/lib/speech/voiceAudio";

const mockSetAudioModeAsync = jest.fn(async (_mode: unknown) => undefined);
const mockStop = jest.fn();
const mockRelease = jest.fn();
const mockPrepare = jest.fn(async (_preset: unknown) => undefined);
const mockRecord = jest.fn();
const mockConstructed = jest.fn((_options: unknown) => undefined);
const mockMetering: { value: number | undefined } = { value: undefined };
/** The last recorder made, so a test can stop it as the system would. */
const mockLast: { recorder: { isRecording: boolean; record: () => void } | null } = { recorder: null };

jest.mock("expo-file-system/legacy", () => ({
  deleteAsync: jest.fn(async () => undefined),
  getInfoAsync: jest.fn(async () => ({ exists: true, size: 1200 })),
  readAsStringAsync: jest.fn(async () => "ZmFrZQ=="),
}));

jest.mock("expo-modules-core", () => ({
  Platform: { OS: "android" },
  requireOptionalNativeModule: jest.fn(() => ({})),
}));

jest.mock("expo-audio", () => ({
  setAudioModeAsync: (mode: unknown) => mockSetAudioModeAsync(mode),
  RecordingPresets: {
    HIGH_QUALITY: { extension: ".m4a", ios: { audioQuality: 127 }, android: { audioEncoder: "aac" } },
  },
  AudioModule: {
    AudioRecorder: class {
      isRecording = false;
      constructor(options: unknown) {
        mockConstructed(options);
        mockLast.recorder = this;
      }
      prepareToRecordAsync = (preset: unknown) => mockPrepare(preset);
      record = () => {
        mockRecord();
        this.isRecording = true;
      };
      getStatus = () => ({ metering: mockMetering.value });
      stop = async () => {
        mockStop();
        this.isRecording = false;
      };
      uri = "";
      release = () => mockRelease();
    },
  },
}));

describe("startVoiceRecording when the mic cannot start", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it.each([
    ["prepare throws", () => mockPrepare.mockRejectedValueOnce(new Error("mic busy"))],
    [
      "record throws",
      () =>
        mockRecord.mockImplementationOnce(() => {
          throw new Error("mic busy");
        }),
    ],
  ])("releases the recorder and restores playback mode when %s", async (_name, arrange) => {
    arrange();

    await expect(startVoiceRecording()).rejects.toThrow("mic busy");

    expect(mockRelease).toHaveBeenCalledTimes(1);
    expect(mockSetAudioModeAsync).toHaveBeenLastCalledWith({
      allowsRecording: false,
      playsInSilentMode: true,
    });
  });

  it("releases and restores playback even after repeated native stop failures", async () => {
    for (let i = 0; i < 10; i++) {
      const recorder = await startVoiceRecording();
      mockStop.mockImplementationOnce(() => { throw new Error("stop failed"); });
      await expect(recorder?.stop()).rejects.toThrow("stop failed");
      expect(mockRelease).toHaveBeenCalledTimes(i + 1);
      expect(mockSetAudioModeAsync).toHaveBeenLastCalledWith(expect.objectContaining({ allowsRecording: false }));
    }
  });

  it("keeps the recorder when recording starts", async () => {
    const recorder = await startVoiceRecording();

    expect(recorder).not.toBeNull();
    expect(mockRelease).not.toHaveBeenCalled();
    expect(mockSetAudioModeAsync).toHaveBeenLastCalledWith({
      allowsRecording: true,
      playsInSilentMode: true,
    });
    // Its level poll runs until the recorder stops.
    await recorder?.stop();
  });
});

describe("startVoiceRecording's level", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    jest.useFakeTimers();
  });
  afterEach(() => jest.useRealTimers());

  it("builds the recorder with metering on, as Android reads it from the recorder alone", async () => {
    await startVoiceRecording();
    expect(mockConstructed).toHaveBeenCalledWith({
      extension: ".m4a",
      isMeteringEnabled: true,
      audioEncoder: "aac",
    });
  });

  it("hands each reading to the waveform as it changes", async () => {
    const recorder = await startVoiceRecording();
    const levels: number[] = [];
    recorder?.subscribeMetering((level) => levels.push(level));
    for (const db of [-55, -30, -10]) {
      mockMetering.value = db;
      jest.advanceTimersByTime(60);
    }
    expect(levels).toHaveLength(3);
    expect(levels[2]).toBeGreaterThan(levels[1]);
    expect(levels[1]).toBeGreaterThan(levels[0]);
  });

  it("says once when the system stops the recorder, so a listener is not left waiting", async () => {
    const recorder = await startVoiceRecording();
    const ended = jest.fn();
    recorder?.subscribeEnded?.(ended);
    jest.advanceTimersByTime(600);
    expect(ended).not.toHaveBeenCalled();
    // A call came in: the native recorder stopped with no word to the app.
    if (mockLast.recorder) mockLast.recorder.isRecording = false;
    jest.advanceTimersByTime(600);
    expect(ended).toHaveBeenCalledTimes(1);
  });

  it("says a recorder that never started has ended, once its start has had time", async () => {
    const recorder = await startVoiceRecording();
    // record() returned, but the native side never began.
    if (mockLast.recorder) mockLast.recorder.isRecording = false;
    const ended = jest.fn();
    recorder?.subscribeEnded?.(ended);
    jest.advanceTimersByTime(1_500);
    expect(ended).not.toHaveBeenCalled();
    jest.advanceTimersByTime(1_000);
    expect(ended).toHaveBeenCalledTimes(1);
  });

  it("says nothing when the app stops the recorder itself", async () => {
    const recorder = await startVoiceRecording();
    const ended = jest.fn();
    recorder?.subscribeEnded?.(ended);
    jest.advanceTimersByTime(120);
    await recorder?.stop();
    jest.advanceTimersByTime(3_000);
    expect(ended).not.toHaveBeenCalled();
  });
});
