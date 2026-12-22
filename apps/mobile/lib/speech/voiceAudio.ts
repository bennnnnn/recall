/** Guarded loader for expo-audio — probe the native registry before requiring JS. */

import { Platform, requireOptionalNativeModule } from "expo-modules-core";
import { deleteAsync, getInfoAsync, readAsStringAsync } from "expo-file-system/legacy";
import { sleep } from "@/lib/scheduleTimeout";


type ExpoAudioModule = typeof import("expo-audio");

/** undefined = not loaded yet; null = unavailable or failed to load. */
let audioModule: ExpoAudioModule | null | undefined;

const MIN_RECORDING_BYTES = 800;

const MIME_BY_EXT: Record<string, string> = {
  m4a: "audio/m4a",
  mp4: "audio/mp4",
  caf: "audio/x-caf",
  "3gp": "audio/3gpp",
  webm: "audio/webm",
  wav: "audio/wav",
};

/** Sync require keeps expo-audio in the main bundle (async import() breaks Metro module IDs).
 * Dictation and live talk both record with it, in Expo Go too; live dictation's WebRTC is gated separately. */
export function loadExpoAudio(): ExpoAudioModule | null {
  if (audioModule === null) return null;
  if (audioModule) return audioModule;
  try {
    if (!requireOptionalNativeModule("ExpoAudio")) {
      audioModule = null;
      return null;
    }
    // eslint-disable-next-line @typescript-eslint/no-require-imports -- sync, only once its native module is in this build
    audioModule = require("expo-audio") as ExpoAudioModule;
    return audioModule;
  } catch {
    audioModule = null;
    return null;
  }
}

export function isVoiceInputAvailable(): boolean {
  return loadExpoAudio() !== null;
}

/** The level for the waveform (0 to 1) and the reading it came from, in dBFS (undefined: none). */
type MeterListener = (level: number, db?: number) => void;

type StopOptions = {
  /**
   * Leave the audio session in record mode: the recorder hands the mic to a live call that
   * keeps capturing. Switching to playback there turned that call's microphone off on iOS,
   * and on Android reset the audio mode under it.
   */
  keepAudioMode?: boolean;
};

export type VoiceRecorder = {
  /** Stops recording; the clip's file, which the caller deletes (`deleteVoiceRecording`). */
  stop: (options?: StopOptions) => Promise<string | null>;
  subscribeMetering: (listener: MeterListener) => () => void;
  /**
   * The recorder stopped by itself, or never started: a call came in, another app took the
   * mic, a headset went. Its levels stop with it, so a listener waiting on them would wait for
   * ever. Said once.
   */
  subscribeEnded?: (listener: () => void) => () => void;
};

/** A recorder not recording this long after its start never started. */
const RECORDER_START_GRACE_MS = 2_000;

/**
 * What a recorder's `metering` measures, in dBFS (-160 is no reading). iOS reports the
 * average power of the sound (AVAudioRecorder `averagePower`); Android the loudest sample
 * since the last read (MediaRecorder `getMaxAmplitude`, as 20·log10(peak / 32767)).
 */
type MeterKind = "average" | "peak";

function platformMeterKind(): MeterKind {
  return Platform.OS === "android" ? "peak" : "average";
}

/**
 * Where each kind of reading rests, in dBFS. A voice's peaks stand about 12 dB over its average
 * power (speech's crest factor), so a quiet room's peaks sit 12 dB higher than its average does.
 * Both fill at full scale (0 dBFS), the loudest a peak can read.
 */
const METER_FLOOR_DB: Record<MeterKind, number> = { average: -60, peak: -48 };

/**
 * Map a recorder's dB metering to a 0–1 visual level, from the floor its kind rests at to full
 * scale: the same voice draws much the same bars on either phone, a quiet room stays low on
 * Android too, and a loud voice reaches full height on both.
 */
export function meteringLevel(db: number | undefined, kind: MeterKind = platformMeterKind()): number {
  if (db == null || db <= -160) return 0.12;
  const floor = METER_FLOOR_DB[kind];
  const clamped = Math.max(floor, Math.min(0, db));
  return 0.1 + ((clamped - floor) / -floor) * 0.9;
}

export function normalizeRecordingUri(uri: string): string {
  if (uri.startsWith("file://")) return uri;
  return `file://${uri}`;
}

export function speechUploadFromUri(uri: string): { uri: string; name: string; type: string } {
  const normalized = normalizeRecordingUri(uri);
  const fileName = normalized.split("/").pop() ?? "speech.m4a";
  const ext = fileName.includes(".") ? (fileName.split(".").pop()?.toLowerCase() ?? "m4a") : "m4a";
  const name = fileName.includes(".") ? fileName : `speech.${ext}`;
  return {
    uri: normalized,
    name,
    type: MIME_BY_EXT[ext] ?? "audio/m4a",
  };
}

async function waitForRecordingFile(uri: string, attempts = 5): Promise<number | null> {
  for (let i = 0; i < attempts; i += 1) {
    try {
      const info = await getInfoAsync(uri);
      const size = info.exists ? (info.size ?? 0) : 0;
      if (size >= MIN_RECORDING_BYTES) return size;
    } catch {
      /* retry */
    }
    await sleep(120);
  }
  return null;
}

export async function readRecordingBase64(uri: string): Promise<string | null> {
  const upload = speechUploadFromUri(uri);
  const size = await waitForRecordingFile(upload.uri);
  if (!size) return null;
  try {
    return await readAsStringAsync(upload.uri, { encoding: "base64" });
  } catch {
    return null;
  }
}

/**
 * The microphone, asked for only when it is not already allowed. On Android a request opens the
 * system's permission screen even for a granted permission: it shows for an instant and sends the
 * app to the background, which hangs up a live talk call (`liveTalkShouldCloseOnAppState`).
 */
export async function requestVoicePermission(mod: ExpoAudioModule): Promise<VoicePermission> {
  const current = await mod.getRecordingPermissionsAsync();
  if (current.granted || !current.canAskAgain) return { granted: current.granted, askedNow: false };
  return { granted: (await mod.requestRecordingPermissionsAsync()).granted, askedNow: true };
}

/**
 * The microphone's answer. `askedNow`: the phone's own Allow prompt showed this time, so a no is
 * the user's answer, left alone; without it a no is an earlier refusal only Settings can undo.
 */
type VoicePermission = { granted: boolean; askedNow: boolean };

/** Switch the session to playback so TTS works after the mic (incl. silent switch). */
export async function preparePlaybackAudioMode(): Promise<void> {
  const mod = loadExpoAudio();
  if (!mod) return;
  try {
    await mod.setAudioModeAsync({
      allowsRecording: false,
      playsInSilentMode: true,
    });
  } catch {
    /* native module can throw if audio is already tearing down */
  }
}

/**
 * The composer's mic stops here, before the 5MB upload cap (its recording and live call alike).
 * Live talk's turn is held to `liveVad`'s `MAX_TURN_MS`, counted from the speech instead.
 */
export const VOICE_MAX_RECORDING_MS = 45_000;

type RecordingPreset = {
  extension?: string;
  sampleRate?: number;
  numberOfChannels?: number;
  bitRate?: number;
  isMeteringEnabled?: boolean;
  ios?: Record<string, unknown>;
  android?: Record<string, unknown>;
  web?: Record<string, unknown>;
};

/** Expo's high-quality preset with metering on, so the mic level drives the waveform. */
export function meteredRecordingOptions(highQuality: RecordingPreset): RecordingPreset {
  return { ...highQuality, isMeteringEnabled: true };
}

/**
 * The options a native recorder is built with: the shared fields and this platform's own
 * block, flattened as expo-audio's `useAudioRecorder` does (its `createRecordingOptions` is
 * not exported). Android takes metering on or off from these alone: `prepareToRecordAsync`'s
 * options never turn it on (expo-audio 58, AudioRecorder.kt), so a recorder built with `{}`
 * reported no level and the waveform barely moved.
 */
export function nativeRecorderOptions(preset: RecordingPreset, os: string): Record<string, unknown> {
  const { ios, android, web, ...shared } = preset;
  const own = os === "ios" ? ios : os === "android" ? android : web;
  return { ...shared, ...own };
}

let exclusiveMicStop: (() => Promise<void>) | null = null;

/** Stop dictation so WebRTC can take the mic. Do not call expo-audio
 *  setAudioModeAsync here — after read-aloud that leaves the session in
 *  playback and WebRTC capture stays silent. */
export async function yieldMicToWebRtc(): Promise<void> {
  const stop = exclusiveMicStop;
  exclusiveMicStop = null;
  if (!stop) return;
  try {
    await stop();
  } catch {
    /* WebRTC still needs the session */
  }
}

function releaseRecorder(recorder: { release?: () => void }): void {
  try {
    recorder.release?.();
  } catch {
    /* already released */
  }
}

/** Delete a recording once it has been sent or dropped: the app keeps no voice on disk. */
export async function deleteVoiceRecording(uri: string | null | undefined): Promise<void> {
  if (!uri) return;
  await deleteAsync(uri, { idempotent: true }).catch(() => undefined);
}


export async function startVoiceRecording(): Promise<VoiceRecorder | null> {
  const mod = loadExpoAudio();
  if (!mod) return null;

  await mod.setAudioModeAsync({
    allowsRecording: true,
    playsInSilentMode: true,
  });

  const preset = meteredRecordingOptions(mod.RecordingPresets.HIGH_QUALITY);
  const recorder = new mod.AudioModule.AudioRecorder(
    nativeRecorderOptions(preset, Platform.OS) as ConstructorParameters<typeof mod.AudioModule.AudioRecorder>[0],
  );
  try {
    await recorder.prepareToRecordAsync(
      preset as Parameters<typeof recorder.prepareToRecordAsync>[0],
    );
    recorder.record();
  } catch (error) {
    // A busy mic (a call, another app) fails here: free the native recorder and
    // leave record mode, or read-aloud afterwards plays through the earpiece.
    releaseRecorder(recorder);
    await preparePlaybackAudioMode();
    throw error;
  }

  const listeners = new Set<MeterListener>();
  const ended = new Set<() => void>();
  const startedAt = Date.now();
  let sawRecording = false;
  let stopping = false;
  const tick = setInterval(() => {
    if (!recorder.isRecording) {
      if (stopping || !(sawRecording || Date.now() - startedAt >= RECORDER_START_GRACE_MS)) return;
      clearInterval(tick);
      ended.forEach((listener) => listener());
      ended.clear();
      return;
    }
    sawRecording = true;
    try {
      const db = recorder.getStatus().metering;
      const level = meteringLevel(db);
      listeners.forEach((listener) => listener(level, db));
    } catch {
      /* best-effort metering */
    }
  }, 60);

  const stopMic = async () => {
    stopping = true;
    ended.clear();
    clearInterval(tick);
    if (recorder.isRecording) {
      await recorder.stop();
    }
  };

  exclusiveMicStop = stopMic;
  return {
    stop: async (options?: StopOptions) => {
      if (exclusiveMicStop === stopMic) exclusiveMicStop = null;
      let rawUri;
      try {
        await stopMic();
        rawUri = recorder.uri;
      } finally {
        listeners.clear();
        releaseRecorder(recorder);
        if (!options?.keepAudioMode) await preparePlaybackAudioMode();
      }
      if (!rawUri) return null;
      const uri = normalizeRecordingUri(rawUri);
      const size = await waitForRecordingFile(uri);
      if (!size) {
        await deleteVoiceRecording(uri);
        return null;
      }
      return uri;
    },
    subscribeMetering: (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    subscribeEnded: (listener) => {
      ended.add(listener);
      return () => {
        ended.delete(listener);
      };
    },
  };
}
