/** Device TTS via expo-speech; optional cloud TTS via /speech/tts. */

import { cacheDirectory, deleteAsync, writeAsStringAsync, EncodingType } from "expo-file-system/legacy";
import { AppState, Platform } from "react-native";

import { newAccountFile } from "@/lib/accountFiles";
import {
  PLAYBACK_POLL_MS,
  PLAYBACK_STATUS_MS,
  playbackStatusFinished,
} from "@/features/speech/model/cloudPlayback";
import { NOT_IN_PLAN_CODE } from "@/lib/api/errorBody";
import { markdownToSpeechText } from "@/lib/markdown/plain";
import { readAloudPart } from "@/features/speech/model/readAloudLength";
import {
  endReadAloud,
  readAloudChunk,
  readAloudClipEnded,
  readAloudClipTime,
  readAloudPaused,
  readAloudPlaying,
  startReadAloud,
} from "@/features/speech/model/readAloudSession";
import {
  ClipRefusedError,
  deviceVoiceReads,
  ensureChunk,
  ensurePrefetchState,
  prefetchChunk,
  restoreReading,
  resumePoint,
  type ReadAloudResume,
} from "@/features/speech/model/ttsClipFetch";
import { getTtsModel, TTS_DEVICE_MODEL, TTS_FAST_MODEL } from "@/features/speech/model/ttsPreference";
import { loadExpoAudio, preparePlaybackAudioMode } from "@/lib/speech/voiceAudio";

export { readAloudIsCut } from "@/features/speech/model/readAloudLength";
export type { ReadAloudResume } from "@/features/speech/model/ttsClipFetch";

type SpeechModule = typeof import("expo-speech");

/** undefined = not loaded yet; null = unavailable or failed to load. */
let speechModule: SpeechModule | null | undefined;
let cloudPlayerCleanup: (() => void) | null = null;
let ttsAbort: AbortController | null = null;
/** Bumped on every stop / new speak so in-flight work cannot start device TTS. */
let speakGeneration = 0;
let ttsTapAt = 0;
let ttsStartLoggedFor = -1;

function markTtsTap(): void {
  ttsTapAt = Date.now();
  ttsStartLoggedFor = -1;
}

function ttsElapsedMs(): number {
  return ttsTapAt > 0 ? Date.now() - ttsTapAt : 0;
}

/** Each read-aloud's timings, in a development build only: a release logs nothing per play. */
function logTtsLatency(stage: string, extra?: Record<string, string | number | boolean>): void {
  if (typeof __DEV__ !== "undefined" && __DEV__) console.info("[tts-latency]", { ms: ttsElapsedMs(), stage, ...extra });
}

function logTtsSpeechStarted(): void {
  if (ttsStartLoggedFor === speakGeneration) return;
  ttsStartLoggedFor = speakGeneration;
  logTtsLatency("speech_started");
}

/** Sync require keeps expo-speech in the main bundle (async import() breaks Metro module IDs).
 * Mic permission is not required — read-aloud is independent of voice input. */
function loadSpeech(): SpeechModule | null {
  if (speechModule === null) return null;
  if (speechModule) return speechModule;
  try {
    // eslint-disable-next-line @typescript-eslint/no-require-imports -- sync lazy load preserves Metro module IDs and lets unavailable speech use its existing fallback
    speechModule = require("expo-speech") as SpeechModule;
    return speechModule;
  } catch {
    speechModule = null;
    return null;
  }
}

type PlayResult = { ok: true } | { ok: false; reason: "unavailable" | "error" };
/**
 * How a reading ended. `cut`: the cloud voice read part of the reply, then a later clip could
 * not be had or played; the reading stopped there, and `resume` goes on from that clip.
 * `rate_limited`: the same, the clip refused for this minute (429 `speech_rate_limited` or the
 * API's own rate limit; the day's natural voice used up is `device_voice`, never this), so a
 * Retry a moment later goes on from it, never the whole reply again.
 */
type SpeakResult =
  | PlayResult
  | { ok: false; reason: "cut" | "rate_limited"; resume: ReadAloudResume }
  /** A later clip the server refused for good (another 4xx): asking again gets the same answer. */
  | { ok: false; reason: "refused" };
/** A cloud reading that stopped short names its first unread clip. `device_voice`: the server
 * refused the natural voice for today (`deviceVoiceReads`), and the phone's own voice reads on. */
type CloudReading =
  | { ok: true }
  | {
    ok: false;
    reason: "unavailable" | "error" | "rate_limited" | "refused" | "device_voice";
    at: number;
    /** The server's 403 `not_in_plan`: the phone's copy of the plan is stale (`onPlanRefused`). */
    planRefused?: boolean;
  };

function isCurrentSpeak(generation: number): boolean {
  return generation === speakGeneration;
}

let backgroundStop: { remove: () => void } | null = null;

/**
 * Read-aloud ends when the app goes to the background. expo-audio pauses
 * players there (no `shouldPlayInBackground`), and the clip queue read that
 * pause as the end of a clip: it fetched and started the next clip in the
 * background. One listener for the app's lifetime, added on first use.
 */
function stopReadingInBackground(): void {
  if (backgroundStop) return;
  backgroundStop = AppState.addEventListener("change", (state) => {
    if (state === "background") stopReadingAloud();
  });
}

function stopCloudPlayer(): void {
  const cleanup = cloudPlayerCleanup;
  cloudPlayerCleanup = null;
  if (cloudPlaybackFinish) {
    cloudPlaybackFinish();
    cloudPlaybackFinish = null;
  }
  try {
    cleanup?.();
  } catch {
    /* ignore */
  }
}

function stopDeviceSpeech(): void {
  const Speech = loadSpeech();
  if (!Speech) return;
  try {
    Speech.stop();
  } catch {
    speechModule = null;
  }
}

type PlaybackStatus = {
  didJustFinish?: boolean;
  currentTime?: number;
  duration?: number;
  playing?: boolean;
};

/** Cloud TTS clip playback (expo-audio). Never mix with expo-speech. */
type PlaybackHandle = {
  play: () => void;
  pause: () => void;
  remove: () => void;
  currentTime?: number;
  duration?: number;
  playing?: boolean;
  addListener: (
    event: "playbackStatusUpdate",
    listener: (status: PlaybackStatus) => void,
  ) => { remove: () => void };
};

const CLOUD_PLAYBACK_MAX_MS = 300_000;
/** expo-speech at 1× sounded rushed; this is its normal speed. */
const DEVICE_SPEECH_RATE = 0.92;
let cloudPlaybackFinish: (() => void) | null = null;

/**
 * A clip that has not moved this long after play() never will: the Simulator's audio output
 * failed to open (CoreMedia -12746, "no audio render pipeline") and the player sat at 0:00,
 * "playing", for its five-minute backstop (the owner, 2026-12-13). The reading then counts it
 * failed, and the phone's own voice reads instead. A local clip starts in milliseconds.
 */
const CLOUD_START_DEADLINE_MS = 4_000;

/** True when the clip played to its end (or was stopped); false when it never started. */
function waitUntilPlaybackEnds(player: PlaybackHandle, maxMs = CLOUD_PLAYBACK_MAX_MS): Promise<boolean> {
  return new Promise((resolve) => {
    let settled = false;
    let sawPlaying = false;
    let moved = false;
    // Poll ticks spent unmoved and unpaused: a paused clip's wait does not count.
    let stillTicks = 0;
    let sub: { remove: () => void } | null = null;
    const finish = (played = true) => {
      if (settled) return;
      settled = true;
      if (cloudPlaybackFinish === finish) cloudPlaybackFinish = null;
      clearTimeout(timer);
      clearInterval(poll);
      try {
        sub?.remove();
      } catch {
        /* ignore */
      }
      resolve(played);
    };
    cloudPlaybackFinish = finish;
    // A paused clip stopped playing but has not finished: the player's pause holds it.
    sub = player.addListener("playbackStatusUpdate", (status) => {
      if (status.playing) sawPlaying = true;
      if ((status.currentTime ?? 0) > 0 || status.didJustFinish) moved = true;
      readAloudClipTime(status.currentTime, status.duration);
      if (!readAloudPaused() && playbackStatusFinished({ ...status, sawPlaying })) finish();
    });
    const poll = setInterval(() => {
      if (player.playing) sawPlaying = true;
      if ((player.currentTime ?? 0) > 0) moved = true;
      // A pause starts the wait over: a clip resumed after one gets its full time to start.
      if (readAloudPaused()) stillTicks = 0;
      else if (!moved) {
        stillTicks += 1;
        if (stillTicks * PLAYBACK_POLL_MS >= CLOUD_START_DEADLINE_MS) {
          finish(false);
          return;
        }
      }
      if (
        !readAloudPaused() &&
        playbackStatusFinished({
          currentTime: player.currentTime,
          duration: player.duration,
          playing: player.playing,
          sawPlaying,
        })
      ) {
        finish();
      }
    }, PLAYBACK_POLL_MS);
    // The backstop for a clip that never reports its end; time spent paused does not count.
    const backstop = () => {
      if (readAloudPaused()) timer = setTimeout(backstop, maxMs);
      else finish();
    };
    let timer = setTimeout(backstop, maxMs);
  });
}

async function playCloudBase64(
  audioBase64: string,
  contentType: string,
  generation: number,
  maxWaitMs?: number,
): Promise<PlayResult> {
  const Audio = loadExpoAudio();
  if (!Audio || !cacheDirectory) return { ok: false, reason: "unavailable" };
  if (!isCurrentSpeak(generation)) return { ok: true };
  let written: string | null = null;
  try {
    // Only stop the previous clip — never abort this utterance's fetches.
    stopCloudPlayer();
    stopDeviceSpeech();
    const path = newAccountFile("speech", contentType.includes("wav") ? "wav" : "mp3");
    written = path;
    await writeAsStringAsync(path, audioBase64, { encoding: EncodingType.Base64 });
    if (!isCurrentSpeak(generation)) {
      discardClip(path);
      return { ok: true };
    }
    const player = Audio.createAudioPlayer(path, {
      updateInterval: PLAYBACK_STATUS_MS,
    }) as PlaybackHandle;
    const release = () => {
      try {
        player.pause();
      } catch {
        /* ignore */
      }
      try {
        player.remove();
      } catch {
        /* ignore */
      }
      // Each clip is written fresh; nothing reads this file again.
      void deleteAsync(path, { idempotent: true }).catch(() => undefined);
    };
    cloudPlayerCleanup = release;
    player.play();
    logTtsSpeechStarted();
    readAloudPlaying({ pause: () => player.pause(), resume: () => player.play(), canPause: true }, true);
    const played = await waitUntilPlaybackEnds(player, maxWaitMs ?? CLOUD_PLAYBACK_MAX_MS);
    // Release on finish, not on the next tap: a finished player keeps the
    // audio session in playback and holds the decoder.
    if (cloudPlayerCleanup === release) {
      cloudPlayerCleanup = null;
      release();
      readAloudClipEnded(played);
    }
    // Never started: the reading counts the clip failed, and the phone's voice reads instead.
    return played ? { ok: true } : { ok: false, reason: "error" };
  } catch {
    if (written) discardClip(written);
    return { ok: false, reason: "error" };
  }
}

function discardClip(path: string): void {
  void deleteAsync(path, { idempotent: true }).catch(() => undefined);
}

async function beginDeviceSpeech(
  text: string,
  language: string,
  generation: number,
): Promise<PlayResult> {
  if (!isCurrentSpeak(generation)) return { ok: true };
  await preparePlaybackAudioMode();
  if (!isCurrentSpeak(generation)) return { ok: true };
  const Speech = loadSpeech();
  if (!Speech) return { ok: false, reason: "unavailable" };
  const plain = text.slice(0, 8000).trim();
  if (!plain) return { ok: false, reason: "error" };
  return new Promise((resolve) => {
    try {
      Speech.speak(plain, {
        language,
        rate: DEVICE_SPEECH_RATE,
        onStart: () => {
          logTtsSpeechStarted();
          // expo-speech pauses on iOS only; on Android the player offers Stop alone.
          readAloudPlaying(
            {
              pause: () => Speech.pause(),
              resume: () => Speech.resume(),
              canPause: Platform.OS === "ios",
            },
            false,
          );
        },
        onDone: () => resolve({ ok: true }),
        onStopped: () => resolve({ ok: true }),
        onError: () => resolve({ ok: false, reason: "error" }),
      });
    } catch {
      speechModule = null;
      resolve({ ok: false, reason: "unavailable" });
    }
  });
}

/** A clip after the first, or null when it cannot be had: refused (a 429 or 502), or its download failed. */
function laterClip(state: ReturnType<typeof ensurePrefetchState>, index: number, token: string, signal: AbortSignal) {
  return ensureChunk(state, index, token, signal).catch((error: unknown) => {
    // A refusal is the server's answer: asked again at once it is the same, so no second try
    // here. The reading says why: a minute's limit offers Retry a moment later.
    if (error instanceof ClipRefusedError) throw error;
    logTtsLatency("clip_failed", { chunk: index, error: error instanceof Error ? error.name : typeof error });
    return null;
  });
}

/**
 * The clip the reading plays next. The lead is asked once: when it fails nothing has played,
 * and the phone's voice may read the whole reply. A later clip that fails is asked once more
 * before the reading stops at it: one voice reads a reply, never the phone's after the cloud's.
 */
async function clipToPlay(
  state: ReturnType<typeof ensurePrefetchState>,
  index: number,
  token: string,
  signal: AbortSignal,
) {
  if (index === 0) {
    const cached = Boolean(state.clips[0]);
    logTtsLatency("lead_request", { leadChars: state.chunks[0]?.length ?? 0, chunks: state.chunks.length, cached });
    const lead = await ensureChunk(state, 0, token, signal);
    logTtsLatency(lead ? "lead_ready" : "lead_failed", { cached });
    return lead;
  }
  const clip = await laterClip(state, index, token, signal);
  if (clip || signal.aborted) return clip;
  logTtsLatency("clip_retry", { chunk: index });
  return laterClip(state, index, token, signal);
}

/** Play the reply's clips from `start`, each fetched while the one before it plays. */
async function playChunkPipeline(
  token: string,
  state: ReturnType<typeof ensurePrefetchState>,
  start: number,
  generation: number,
  signal: AbortSignal,
): Promise<CloudReading> {
  let at = start;
  try {
    for (; at < state.chunks.length; at += 1) {
      if (!isCurrentSpeak(generation)) return { ok: true };
      const clip = await clipToPlay(state, at, token, signal);
      if (!isCurrentSpeak(generation)) return { ok: true };
      // A later clip that could not be had stops the reading there, with the rest still to
      // read: the caller offers Retry from this clip.
      if (!clip) return { ok: false, reason: "error", at };
      if (at + 1 < state.chunks.length) {
        void prefetchChunk(state, at + 1, token, signal);
      }
      readAloudChunk(at, state.chunks.length);
      const played = await playCloudBase64(clip.audio_base64, clip.content_type, generation);
      if (!played.ok) return { ...played, at };
    }
    return { ok: true };
  } catch (error) {
    // Stop and the next reading end this one (a new generation). A clip's deadline is an
    // AbortError as well, and still a failure.
    if (!isCurrentSpeak(generation)) return { ok: true };
    logTtsLatency("cloud_failed", { chunk: at, error: error instanceof Error ? error.name : typeof error });
    if (deviceVoiceReads(error)) return { ok: false, reason: "device_voice", at };
    if (error instanceof ClipRefusedError) {
      const planRefused = error.code === NOT_IN_PLAN_CODE;
      return { ok: false, reason: error.status === 429 ? "rate_limited" : "refused", at, planRefused };
    }
    return { ok: false, reason: "error", at };
  }
}

type SpeakOptions = {
  token?: string | null;
  preferCloud?: boolean;
  /** The account's voice setting: the server speaks with it, so a clip kept for another is not reused. */
  voice?: string | null;
  /** Retry after a reading stopped short: go on from its first unread clip, in its voice. */
  resume?: ReadAloudResume;
  /** The natural voice is done for today and the phone's own voice reads (once, as it starts). */
  onDeviceVoice?: () => void;
  /** The server says the plan has no natural voice (403 `not_in_plan`): the phone's copy of the
   * plan is stale (a Pro that lapsed elsewhere), so the account is read again. */
  onPlanRefused?: () => void;
};

/**
 * Cloud TTS plays a finished WAV/MP3 for the first sentence, then the rest.
 * Raw PCM streaming caused static and waited for the full body on device.
 */
export async function speakPlainText(
  text: string,
  language = "en-US",
  options?: SpeakOptions & { preferFast?: boolean },
): Promise<SpeakResult> {
  markTtsTap();
  logTtsLatency("tap");
  stopSpeaking();
  stopReadingInBackground();
  const generation = speakGeneration;
  const plain = readAloudPart(markdownToSpeechText(text));
  if (!plain) return { ok: false, reason: "error" };

  const ttsModel = await getTtsModel();
  if (!isCurrentSpeak(generation)) return { ok: true };

  const token = options?.token ?? null;
  await preparePlaybackAudioMode();
  if (!isCurrentSpeak(generation)) return { ok: true };
  // "Use on-device voice" wins for every plan; `preferCloud` only falls back to the phone.
  const cloudModel = ttsModel === TTS_DEVICE_MODEL ? ttsModel : options?.preferFast ? TTS_FAST_MODEL : ttsModel;
  const useCloud = Boolean(token) && cloudModel !== TTS_DEVICE_MODEL;
  if (!useCloud || !token) {
    return beginDeviceSpeech(plain, language, generation);
  }

  const ac = new AbortController();
  ttsAbort = ac;
  try {
    const state = ensurePrefetchState(plain, { model: cloudModel, voice: options?.voice ?? null, language });
    const resume = options?.resume;
    if (resume) restoreReading(state, resume);
    const played = await playChunkPipeline(token, state, resume?.chunk ?? 0, generation, ac.signal);
    if (played.ok || !isCurrentSpeak(generation)) return { ok: true };
    if (played.planRefused) options?.onPlanRefused?.();
    // Past the day's natural voice the phone's own voice reads what is left (owner, 2026-11-30).
    if (played.reason === "device_voice") {
      options?.onDeviceVoice?.();
      return beginDeviceSpeech(state.chunks.slice(played.at).join(" ") || plain, language, generation);
    }
    // The cloud voice has read part of the reply: the reading stops where it is, for Retry to go
    // on from. Never the phone's voice for the rest (another voice and speed mid-reply), and
    // never the reply again from its start.
    if (played.at > 0) {
      if (played.reason === "refused") return { ok: false, reason: "refused" };
      const reason = played.reason === "rate_limited" ? "rate_limited" : "cut";
      return { ok: false, reason, resume: resumePoint(state, played.at) };
    }
    // No cloud clip could play at all: the phone's voice reads the whole reply, once.
    if (!options?.preferCloud) return { ok: false, reason: played.reason === "unavailable" ? "unavailable" : "error" };
    return beginDeviceSpeech(plain, language, generation);
  } finally {
    if (ttsAbort === ac) ttsAbort = null;
  }
}

/**
 * Read a reply aloud, with the small player over the composer (readAloudSession). The reading
 * belongs to the session, not to the reply's row: it goes on while the reply scrolls away, and
 * the player or the reply's speaker icon stops it.
 */
export async function readReplyAloud(
  messageId: string,
  markdown: string,
  language: string,
  options?: SpeakOptions,
): Promise<SpeakResult> {
  const id = startReadAloud(messageId, stopSpeaking);
  try {
    return await speakPlainText(markdown, language, options);
  } finally {
    endReadAloud(id);
  }
}

/**
 * Play a voice preview (Settings → Voice) once, in the audio session Listen uses, so it obeys
 * the silent switch and ducks other audio the same way. It stops a reading in progress.
 */
export async function playVoicePreview(audioBase64: string, contentType: string): Promise<PlayResult> {
  stopSpeaking();
  stopReadingInBackground();
  const generation = speakGeneration;
  await preparePlaybackAudioMode();
  if (!isCurrentSpeak(generation)) return { ok: true };
  return playCloudBase64(audioBase64, contentType, generation);
}

/** Stop the reading and close its player: its Stop, the app going to the background, sign-out. */
export function stopReadingAloud(): void {
  stopSpeaking();
  endReadAloud();
}

export function stopSpeaking(): void {
  speakGeneration += 1;
  ttsAbort?.abort();
  ttsAbort = null;
  stopCloudPlayer();
  stopDeviceSpeech();
}
