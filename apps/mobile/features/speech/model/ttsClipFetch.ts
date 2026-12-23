/**
 * The cloud voice's clips for read-aloud: one request per chunk of a reply (the first
 * sentence as a short "lead", then the rest), fetched ahead of playback and kept for the
 * reply being read, so a second tap on the same reply plays without asking again.
 *
 * One reading is one voice: the server answers each clip with the voice it played it in
 * (`reading`: its model and language, decided by the lead), and every later clip sends that
 * back, so the server never picks another voice for a clip whose words read differently. A
 * clip its model failed on twice is played by the backup model, whose name comes back the
 * same way and holds for the rest of the reading.
 */

import { getSessionGeneration } from "@/lib/auth/session";
import { requestRaw } from "@/lib/api/client";
import { withDeadline } from "@/lib/api/deadline";
import { readErrorBody } from "@/lib/api/errorBody";
import { readAloudPart } from "@/features/speech/model/readAloudLength";
import { splitTtsChunks } from "@/features/speech/model/ttsLead";

const TTS_JSON_TIMEOUT_MS = 60_000;

/**
 * The server refused the clip (4xx): the day's natural voice is used or paused (429, its
 * `code` says which: `deviceVoiceReads`), too many clips this minute (429
 * `speech_rate_limited`), or the plan has no cloud voice (403). Asking again at once gets the
 * same answer, so the reading says why: the phone's own voice reads, or (the minute's limit)
 * Retry goes on a moment later.
 */
export class ClipRefusedError extends Error {
  constructor(
    readonly status: number,
    readonly code: string | null = null,
  ) {
    super(`TTS clip refused (${status})`);
    this.name = "ClipRefusedError";
  }
}

/**
 * The refusals after which the phone's own voice reads: today's natural-voice characters used
 * (`read_aloud_limit`, apps/api modules/speech/gates.py), the account's daily usage limit
 * (`user_spend_cap`), or voice paused while spend is capped (`voice_spend_cap`). Its voice
 * costs nothing, so a reply is still read, with one line saying why it sounds different.
 */
const DEVICE_VOICE_CODES: ReadonlySet<string> = new Set(["read_aloud_limit", "user_spend_cap", "voice_spend_cap"]);

export function deviceVoiceReads(error: unknown): boolean {
  return error instanceof ClipRefusedError && error.code !== null && DEVICE_VOICE_CODES.has(error.code);
}

/** The voice a reading plays in, as the server named it (`ListenReading`). */
type ListenReading = { alias: string; language: string | null };

type TtsClip = {
  audio_base64: string;
  content_type: string;
  lead_hash?: string | null;
  reading?: ListenReading | null;
};

/**
 * Everything the server's audio depends on besides the text: the user's voice (the server reads
 * it off the account) and the language. Keyed on the text alone, a reply replayed after the
 * voice changed played the old voice.
 */
export type ClipVoice = { voice: string | null; language: string };

type PrefetchState = {
  key: string;
  session: number;
  voice: ClipVoice;
  chunks: string[];
  clips: (TtsClip | null)[];
  inflight: (Promise<TtsClip | null> | null)[];
  leadHash: string | null;
  /** The reading's voice, from the last clip the server answered; sent with each rest clip. */
  reading: ListenReading | null;
  /** The server refused a clip (prefetched or asked): every clip not yet had is refused too. */
  refusal: ClipRefusedError | null;
};

let prefetch: PrefetchState | null = null;

export function clearReadingCache(): void {
  const state = prefetch;
  prefetch = null;
  state?.inflight.fill(null);
  state?.clips.fill(null);
}

function prefetchCacheKey(text: string, { voice, language }: ClipVoice): string {
  return [voice ?? "", language, text].join("\0");
}

async function fetchCloudTtsClip(
  token: string,
  text: string,
  language: string,
  part: "full" | "lead" | "rest",
  signal: AbortSignal,
  leadHash?: string | null,
  reading?: ListenReading | null,
): Promise<TtsClip | null> {
  const plain = readAloudPart(text);
  if (!plain) return null;
  const body: Record<string, string | ListenReading> = {
    text: plain,
    language,
    part,
  };
  if (part === "rest" && leadHash) {
    body.lead_hash = leadHash;
  }
  if (part === "rest" && reading) {
    body.reading = reading;
  }
  // The same deadline and Stop cover both the response headers and the clip or refusal body.
  return withDeadline(TTS_JSON_TIMEOUT_MS, signal, async (deadline) => {
    const response = await requestRaw(
      "/speech/tts",
      token,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: deadline,
      },
      true,
      TTS_JSON_TIMEOUT_MS,
      true,
    );
    return readClip(response);
  });
}

async function readClip(response: Response): Promise<TtsClip | null> {
  if (response.status >= 400 && response.status < 500 && response.status !== 408) {
    throw new ClipRefusedError(response.status, readErrorBody(await response.text()).code);
  }
  if (!response.ok) return null;
  const data = (await response.json()) as {
    audio_base64?: string;
    content_type?: string;
    lead_hash?: string | null;
    reading?: ListenReading | null;
  };
  if (!data.audio_base64) return null;
  return {
    audio_base64: data.audio_base64,
    content_type: data.content_type ?? "audio/mpeg",
    lead_hash: data.lead_hash ?? null,
    reading: data.reading ?? null,
  };
}

function ttsPartForChunk(index: number, total: number): "full" | "lead" | "rest" {
  if (total <= 1) return "full";
  return index === 0 ? "lead" : "rest";
}

export function ensurePrefetchState(text: string, voice: ClipVoice): PrefetchState {
  const key = prefetchCacheKey(text, voice);
  if (prefetch?.session === getSessionGeneration() && prefetch?.key === key) {
    // Each reading asks again: yesterday's refusal (a spent budget) is not today's.
    prefetch.refusal = null;
    return prefetch;
  }
  clearReadingCache();
  const chunks = splitTtsChunks(text);
  const next: PrefetchState = {
    key, session: getSessionGeneration(),
    voice,
    chunks,
    clips: chunks.map(() => null),
    inflight: chunks.map(() => null),
    leadHash: null,
    reading: null,
    refusal: null,
  };
  prefetch = next;
  return next;
}

export function ensureChunk(
  state: PrefetchState,
  index: number,
  token: string,
  signal: AbortSignal,
): Promise<TtsClip | null> {
  if (state.session !== getSessionGeneration() || state !== prefetch) return Promise.resolve(null);
  const cached = state.clips[index];
  if (cached) {
    keepReading(state, cached);
    return Promise.resolve(cached);
  }
  if (state.refusal) return Promise.reject(state.refusal);
  const pending = state.inflight[index];
  if (pending) return pending;
  const chunk = state.chunks[index];
  if (!chunk) return Promise.resolve(null);
  const request = fetchCloudTtsClip(
    token,
    chunk,
    state.voice.language,
    ttsPartForChunk(index, state.chunks.length),
    signal,
    state.leadHash,
    state.reading,
  )
    .then((clip) => {
      if (state.session !== getSessionGeneration() || state !== prefetch) return null;
      if (clip) keepReading(state, clip);
      if (state.clips[index] == null) state.clips[index] = clip;
      if (state.inflight[index] === request) state.inflight[index] = null;
      return state.clips[index];
    })
    .catch((error: unknown) => {
      if (state.inflight[index] === request) state.inflight[index] = null;
      if (error instanceof ClipRefusedError) state.refusal = error;
      // Only the reading's own Stop is a cancel. A deadline is an AbortError too, and a failure:
      // the reading asks for the clip again rather than end mid-reply.
      if (signal.aborted) return state.clips[index];
      throw error;
    });
  state.inflight[index] = request;
  return request;
}

/** What a clip says of its reading: the lead's hash, and the voice later clips keep. */
function keepReading(state: PrefetchState, clip: TtsClip): void {
  if (clip.lead_hash) state.leadHash = clip.lead_hash;
  if (clip.reading) state.reading = clip.reading;
}

/**
 * Where a reading that stopped short goes on from: its first unread clip, with the lead's hash
 * and the voice it was playing in, so Retry asks for that clip, in that voice, even when
 * another reply was read in between.
 */
export type ReadAloudResume = { chunk: number; leadHash: string | null; reading: ListenReading | null };

export function resumePoint(state: PrefetchState, chunk: number): ReadAloudResume {
  return { chunk, leadHash: state.leadHash, reading: state.reading };
}

/** Back on a reading that stopped short: what its clips have not told this state yet. */
export function restoreReading(state: PrefetchState, resume: ReadAloudResume): void {
  state.leadHash ??= resume.leadHash;
  state.reading ??= resume.reading;
}

/**
 * Ask for a chunk before the reading reaches it. Nothing awaits this request yet, so its
 * rejection is handled here: a cancel (Stop, or the next reply read) settles it unseen, and a
 * failure (a deadline included) is the reading's to meet when it asks for the chunk again on
 * reaching it. Left to `void`, a Stop during the first clip logged the second clip's cancelled
 * download as "Uncaught (in promise)".
 */
export function prefetchChunk(
  state: PrefetchState,
  index: number,
  token: string,
  signal: AbortSignal,
): Promise<void> {
  return ensureChunk(state, index, token, signal).then(
    () => undefined,
    (error: unknown) => {
      // A development build says why; a release logs nothing per play.
      if (signal.aborted || typeof __DEV__ === "undefined" || !__DEV__) return;
      console.info("[tts-latency]", { stage: "prefetch_failed", chunk: index, error: errorName(error) });
    },
  );
}

function errorName(error: unknown): string {
  return error instanceof Error ? error.name : typeof error;
}
