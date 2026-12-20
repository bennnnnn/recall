import {
  isVoiceInputAvailable,
  loadExpoAudio,
  meteredRecordingOptions,
  meteringLevel,
  nativeRecorderOptions,
  normalizeRecordingUri,
  requestVoicePermission,
  speechUploadFromUri,
} from "@/lib/speech/voiceAudio";

jest.mock("expo-file-system/legacy", () => ({
  getInfoAsync: jest.fn(async () => ({ exists: true, size: 1200 })),
  readAsStringAsync: jest.fn(async () => "ZmFrZQ=="),
}));

jest.mock("expo-modules-core", () => ({
  requireOptionalNativeModule: jest.fn(() => null),
}));

jest.mock("expo-audio", () => {
  throw new Error("Cannot find native module 'ExpoAudio'");
});

describe("voiceAudio", () => {
  it("loadExpoAudio returns null when native module is missing", () => {
    expect(loadExpoAudio()).toBeNull();
  });

  it("isVoiceInputAvailable is false when expo-audio fails to load", () => {
    expect(isVoiceInputAvailable()).toBe(false);
  });

  it("normalizes recording uri", () => {
    expect(normalizeRecordingUri("/tmp/speech.m4a")).toBe("file:///tmp/speech.m4a");
    expect(normalizeRecordingUri("file:///tmp/speech.m4a")).toBe("file:///tmp/speech.m4a");
  });

  it("builds upload metadata from uri", () => {
    expect(speechUploadFromUri("file:///cache/recording.m4a")).toEqual({
      uri: "file:///cache/recording.m4a",
      name: "recording.m4a",
      type: "audio/m4a",
    });
    expect(speechUploadFromUri("file:///cache/speech.wav")).toEqual({
      uri: "file:///cache/speech.wav",
      name: "speech.wav",
      type: "audio/wav",
    });
  });

  it("records Expo's high-quality preset with metering on", () => {
    expect(meteredRecordingOptions({ extension: ".m4a", sampleRate: 44100 })).toEqual({
      extension: ".m4a",
      sampleRate: 44100,
      isMeteringEnabled: true,
    });
  });

  it("builds the native recorder with metering on and this platform's own block", () => {
    const preset = meteredRecordingOptions({
      extension: ".m4a",
      sampleRate: 44100,
      android: { outputFormat: "mpeg4", audioEncoder: "aac" },
      ios: { audioQuality: 127 },
      web: { mimeType: "audio/webm" },
    });
    // Android reads metering's switch from the recorder's own options only: built with `{}`,
    // it never reported a level and the waveform barely moved.
    expect(nativeRecorderOptions(preset, "android")).toEqual({
      extension: ".m4a",
      sampleRate: 44100,
      isMeteringEnabled: true,
      outputFormat: "mpeg4",
      audioEncoder: "aac",
    });
    expect(nativeRecorderOptions(preset, "ios")).toEqual({
      extension: ".m4a",
      sampleRate: 44100,
      isMeteringEnabled: true,
      audioQuality: 127,
    });
  });
});

describe("the dictation waveform's level", () => {
  it("rests low with no reading", () => {
    expect(meteringLevel(undefined, "average")).toBe(0.12);
    expect(meteringLevel(-160, "peak")).toBe(0.12);
  });

  it("maps iOS's average power from -60 dB (floor) to 0 dB (full)", () => {
    expect(meteringLevel(-60, "average")).toBeCloseTo(0.1);
    expect(meteringLevel(-30, "average")).toBeCloseTo(0.55);
    expect(meteringLevel(0, "average")).toBeCloseTo(1);
  });

  it("maps Android's peaks from 12 dB above the average's floor to full scale", () => {
    // A voice's peaks read about 12 dB over its average power: a quiet room rests on the floor.
    expect(meteringLevel(-48, "peak")).toBeCloseTo(meteringLevel(-60, "average"));
    expect(meteringLevel(-50, "peak")).toBeCloseTo(0.1);
    // Speech climbs the bars, and a loud voice fills them (a peak never reads over 0 dBFS).
    expect(meteringLevel(-15, "peak")).toBeGreaterThan(0.6);
    expect(meteringLevel(-3, "peak")).toBeGreaterThan(0.9);
    expect(meteringLevel(0, "peak")).toBeCloseTo(1);
  });

  it("moves with the voice on both platforms", () => {
    for (const kind of ["average", "peak"] as const) {
      const levels = [-55, -40, -25, -10].map((db) => meteringLevel(db, kind));
      expect(levels).toEqual([...levels].sort((a, b) => a - b));
      expect(levels[3] - levels[0]).toBeGreaterThan(0.45);
    }
  });
});

describe("the microphone permission", () => {
  type Mod = Parameters<typeof requestVoicePermission>[0];
  const mod = (current: { granted: boolean; canAskAgain: boolean }) => {
    const request = jest.fn(async () => ({ granted: true, canAskAgain: true }));
    const fake = { getRecordingPermissionsAsync: jest.fn(async () => current), requestRecordingPermissionsAsync: request };
    return { fake: fake as unknown as Mod, request };
  };

  it("asks nothing when it is already allowed: Android's prompt would background the app", async () => {
    const { fake, request } = mod({ granted: true, canAskAgain: true });
    await expect(requestVoicePermission(fake)).resolves.toMatchObject({ granted: true });
    expect(request).not.toHaveBeenCalled();
  });

  it("asks when it can, and not once the user said never", async () => {
    const asked = mod({ granted: false, canAskAgain: true });
    await expect(requestVoicePermission(asked.fake)).resolves.toEqual({ granted: true, askedNow: true });
    expect(asked.request).toHaveBeenCalledTimes(1);
    const refused = mod({ granted: false, canAskAgain: false });
    await expect(requestVoicePermission(refused.fake)).resolves.toEqual({ granted: false, askedNow: false });
    expect(refused.request).not.toHaveBeenCalled();
  });

  it("says a no on the prompt just shown was asked now: the user's answer, not a Settings case", async () => {
    const { fake, request } = mod({ granted: false, canAskAgain: true });
    request.mockResolvedValueOnce({ granted: false, canAskAgain: false });
    await expect(requestVoicePermission(fake)).resolves.toEqual({ granted: false, askedNow: true });
  });
});
