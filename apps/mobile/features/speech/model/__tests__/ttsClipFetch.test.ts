import { abortError } from "@/lib/api/deadline";
import {
  clearReadingCache,
  ensureChunk,
  ensurePrefetchState,
  prefetchChunk,
  restoreReading,
  resumePoint,
  type ClipVoice,
} from "@/features/speech/model/ttsClipFetch";

let mockSession = 0;
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => mockSession }));
jest.mock("@/lib/api/client", () => ({ requestRaw: jest.fn() }));
jest.mock("@/lib/markdown/plain", () => ({ markdownToSpeechText: (text: string) => text }));
jest.mock("@/features/speech/model/ttsLead", () => ({
  splitTtsChunks: (text: string) => text.split("|"),
}));

const { requestRaw } = jest.requireMock<{ requestRaw: jest.Mock }>("@/lib/api/client");

/** A clip request that waits until its signal aborts, then rejects as the API client does. */
function downloadUntilCancelled(): void {
  requestRaw.mockImplementationOnce(
    (_path: string, _token: string, init: RequestInit) =>
      new Promise((_resolve, reject) => {
        init.signal?.addEventListener("abort", () => reject(abortError()));
      }),
  );
}

let readings = 0;
/** A reply of two clips, read for the first time. */
function freshReading() {
  readings += 1;
  return ensurePrefetchState(`first ${readings}|second ${readings}`, VOICE);
}

const VOICE: ClipVoice = { voice: null, language: "en-US" };
const clip = (audio: string) => ({ ok: true, json: async () => ({ audio_base64: audio, content_type: "audio/mpeg" }) });

/** The build flag React Native sets; this node project has none until a test sets it. */
const build = globalThis as { __DEV__?: boolean };

describe("a clip fetched ahead of the reading", () => {
  beforeEach(() => {
    requestRaw.mockReset();
    jest.spyOn(console, "info").mockImplementation(() => {});
    build.__DEV__ = true;
  });
  afterEach(() => {
    jest.restoreAllMocks();
    delete build.__DEV__;
  });

  it("drops cached audio across sessions and rejects a late clip after sign-out", async () => {
    const state = ensurePrefetchState("same text", VOICE);
    const signal = new AbortController().signal;
    requestRaw.mockResolvedValueOnce(clip("private"));
    await ensureChunk(state, 0, "a", signal);
    expect(state.clips[0]).not.toBeNull();
    mockSession++;
    const next = ensurePrefetchState("same text", VOICE);
    expect(next).not.toBe(state);
    expect(state.clips[0]).toBeNull();
    requestRaw.mockResolvedValueOnce(clip("late"));
    const pending = ensureChunk(next, 0, "b", signal);
    clearReadingCache();
    await expect(pending).resolves.toBeNull();
    expect(next.clips[0]).toBeNull();
    expect(requestRaw).toHaveBeenCalledTimes(2);
  });

  it("logs nothing in a release build when a download fails", async () => {
    build.__DEV__ = false;
    requestRaw.mockRejectedValueOnce(new TypeError("Network request failed"));
    await expect(prefetchChunk(freshReading(), 1, "tok", new AbortController().signal)).resolves.toBeUndefined();
    expect(console.info).not.toHaveBeenCalled();
  });

  it("settles, unreported, when Stop cancels its download", async () => {
    const state = freshReading();
    const stop = new AbortController();
    downloadUntilCancelled();

    const prefetch = prefetchChunk(state, 1, "tok", stop.signal);
    stop.abort();

    // Left unhandled, this rejection reached the console as "Uncaught (in promise)".
    await expect(prefetch).resolves.toBeUndefined();
    expect(console.info).not.toHaveBeenCalled();
    expect(state.inflight[1]).toBeNull();
  });

  it("settles when its download fails, and the reading asks for the clip again", async () => {
    const state = freshReading();
    requestRaw.mockRejectedValueOnce(new TypeError("Network request failed"));

    await expect(prefetchChunk(state, 1, "tok", new AbortController().signal)).resolves.toBeUndefined();
    expect(console.info).toHaveBeenCalledWith(
      "[tts-latency]",
      expect.objectContaining({ stage: "prefetch_failed", chunk: 1, error: "TypeError" }),
    );

    requestRaw.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ audio_base64: "QUJD", content_type: "audio/mpeg" }),
    });
    await expect(ensureChunk(state, 1, "tok", new AbortController().signal)).resolves.toMatchObject({
      audio_base64: "QUJD",
    });
    expect(requestRaw).toHaveBeenCalledTimes(2);
  });

  it("is the clip the reading then awaits, and a cancel resolves it to nothing", async () => {
    const state = freshReading();
    const stop = new AbortController();
    downloadUntilCancelled();

    const prefetch = prefetchChunk(state, 1, "tok", stop.signal);
    const awaited = ensureChunk(state, 1, "tok", stop.signal);
    stop.abort();

    await expect(awaited).resolves.toBeNull();
    await expect(prefetch).resolves.toBeUndefined();
    expect(requestRaw).toHaveBeenCalledTimes(1);
  });

  it("takes the request's own deadline for a failure, not a Stop", async () => {
    // A deadline is an AbortError too, with the reading's own signal untouched.
    const reading = new AbortController();
    requestRaw.mockRejectedValueOnce(abortError());
    await expect(ensureChunk(freshReading(), 1, "tok", reading.signal)).rejects.toMatchObject({
      name: "AbortError",
    });

    requestRaw.mockRejectedValueOnce(abortError());
    await expect(prefetchChunk(freshReading(), 1, "tok", reading.signal)).resolves.toBeUndefined();
    expect(console.info).toHaveBeenCalledWith(
      "[tts-latency]",
      expect.objectContaining({ stage: "prefetch_failed", chunk: 1, error: "AbortError" }),
    );
  });
});

// Change the voice, replay the same reply: the clip kept for the old voice played.
describe("the clips kept for a reply", () => {
  beforeEach(() => requestRaw.mockReset());

  it("are the reply's while its voice and language stay the same", async () => {
    const text = "kept|reply";
    requestRaw.mockResolvedValueOnce(clip("QUJD"));
    const first = ensurePrefetchState(text, VOICE);
    await ensureChunk(first, 0, "tok", new AbortController().signal);
    expect(ensurePrefetchState(text, { ...VOICE })).toBe(first);
    expect(requestRaw).toHaveBeenCalledTimes(1);
  });

  it.each<[string, Partial<ClipVoice>]>([
    ["voice", { voice: "cedar" }],
    ["language", { language: "de-DE" }],
  ])("are asked for again when the %s changes, in that language", async (what, change) => {
    const text = `changed ${what}|reply`;
    requestRaw.mockResolvedValueOnce(clip("T0xE")).mockResolvedValueOnce(clip("TkVX"));
    const before = ensurePrefetchState(text, VOICE);
    await ensureChunk(before, 0, "tok", new AbortController().signal);
    const after = ensurePrefetchState(text, { ...VOICE, ...change });
    expect(after).not.toBe(before);
    await expect(ensureChunk(after, 0, "tok", new AbortController().signal)).resolves.toMatchObject({ audio_base64: "TkVX" });
    const body = JSON.parse(requestRaw.mock.calls[1]?.[2]?.body as string) as Record<string, string>;
    expect(body).toMatchObject({ language: change.language ?? "en-US" });
    expect(body).not.toHaveProperty("model");
  });
});

// Each clip's voice was decided on the server by its own words: a reply's voice changed mid-way.
describe("the voice a reading plays in", () => {
  beforeEach(() => requestRaw.mockReset());

  const answer = (extra: Record<string, unknown>) => ({
    ok: true,
    json: async () => ({ audio_base64: "QUJD", content_type: "audio/mpeg", ...extra }),
  });
  const sent = (call: number) => JSON.parse(requestRaw.mock.calls[call]?.[2]?.body as string) as Record<string, unknown>;

  it("is the lead's, sent back with every rest clip, and the backup's once the server names it", async () => {
    const lead = { alias: "speech-tts-kokoro-model", language: "es" };
    const backup = { alias: "speech-tts-gemini-lite-model", language: "es" };
    requestRaw
      .mockResolvedValueOnce(answer({ lead_hash: "abc", reading: lead }))
      .mockResolvedValueOnce(answer({ reading: backup }))
      .mockResolvedValueOnce(answer({ reading: backup }));
    const state = ensurePrefetchState("uno|dos|tres", VOICE);
    const signal = new AbortController().signal;
    for (const index of [0, 1, 2]) await ensureChunk(state, index, "tok", signal);

    expect(sent(0)).toMatchObject({ part: "lead" });
    expect(sent(0)).not.toHaveProperty("reading");
    expect(sent(1)).toMatchObject({ part: "rest", lead_hash: "abc", reading: lead });
    expect(sent(2)).toMatchObject({ part: "rest", lead_hash: "abc", reading: backup });
  });

  it("is kept for Retry, which restores it on a reading started afresh", async () => {
    const lead = { alias: "speech-tts-kokoro-model", language: "en" };
    requestRaw.mockResolvedValueOnce(answer({ lead_hash: "h", reading: lead }));
    const state = ensurePrefetchState("kept lead|kept rest", VOICE);
    await ensureChunk(state, 0, "tok", new AbortController().signal);
    const resume = resumePoint(state, 1);
    expect(resume).toEqual({ chunk: 1, leadHash: "h", reading: lead });

    ensurePrefetchState("another reply", VOICE);
    const again = ensurePrefetchState("kept lead|kept rest", VOICE);
    restoreReading(again, resume);
    requestRaw.mockResolvedValueOnce(answer({ reading: lead }));
    await ensureChunk(again, 1, "tok", new AbortController().signal);
    expect(sent(1)).toMatchObject({ text: "kept rest", part: "rest", lead_hash: "h", reading: lead });
  });
});
