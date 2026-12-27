import { deleteAsync, writeAsStringAsync } from "expo-file-system/legacy";

import {
  playVoicePreview,
  readReplyAloud,
  speakPlainText,
  stopReadingAloud,
  stopSpeaking,
  stopVoicePreview,
} from "@/features/speech/model/pronunciation";
import {
  pauseReadAloud,
  readAloudSession,
  resumeReadAloud,
} from "@/features/speech/model/readAloudSession";

type StatusListener = (status: {
  didJustFinish?: boolean;
  playing?: boolean;
  currentTime?: number;
  duration?: number;
}) => void;
type FakePlayer = {
  play: jest.Mock;
  pause: jest.Mock;
  remove: jest.Mock;
  addListener: jest.Mock;
  setPlaybackRate: jest.Mock;
  playing: boolean;
  currentTime: number;
  duration: number;
  emit: StatusListener;
};

const mockPlayers: FakePlayer[] = [];
const mockAppStateHandlers = new Set<(state: string) => void>();

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));

jest.mock("react-native", () => ({
  AppState: {
    addEventListener: (_event: string, handler: (state: string) => void) => {
      mockAppStateHandlers.add(handler);
      return { remove: () => mockAppStateHandlers.delete(handler) };
    },
  },
}));
jest.mock("expo-file-system/legacy", () => ({
  cacheDirectory: "file:///cache/",
  EncodingType: { Base64: "base64" },
  writeAsStringAsync: jest.fn(async () => undefined),
  deleteAsync: jest.fn(async () => undefined),
}));
jest.mock("expo-speech", () => ({ speak: jest.fn(), stop: jest.fn() }));
jest.mock("@/lib/api/client", () => ({
  requestRaw: jest.fn(async () => ({
    ok: true,
    json: async () => ({ audio_base64: "QUJD", content_type: "audio/mpeg" }),
  })),
}));
jest.mock("@/lib/speech/voiceAudio", () => ({
  preparePlaybackAudioMode: jest.fn(async () => undefined),
  loadExpoAudio: () => ({
    createAudioPlayer: () => {
      let listener: StatusListener = () => {};
      const player: FakePlayer = {
        play: jest.fn(),
        pause: jest.fn(),
        remove: jest.fn(),
        setPlaybackRate: jest.fn(),
        addListener: jest.fn((_event: string, next: StatusListener) => {
          listener = next;
          return { remove: jest.fn() };
        }),
        playing: false,
        currentTime: 0,
        duration: 0,
        emit: (status) => listener(status),
      };
      mockPlayers.push(player);
      return player;
    },
  }),
}));
jest.mock("@/lib/markdown/plain", () => ({ markdownToSpeechText: (text: string) => text }));
jest.mock("@/features/speech/model/ttsLead", () => ({
  splitTtsChunks: (text: string) => text.split("|"),
}));
async function flush(): Promise<void> {
  for (let i = 0; i < 60; i += 1) await Promise.resolve();
}

/** A clip the server answers, with what else its response names (`lead_hash`, `reading`). */
function ok(audio: string, extra: Record<string, unknown> = {}) {
  return { ok: true, json: async () => ({ audio_base64: audio, content_type: "audio/mpeg", ...extra }) };
}

/** The bodies of every /speech/tts request made. */
function bodies(requestRaw: jest.Mock): Record<string, unknown>[] {
  return requestRaw.mock.calls.map((call) => JSON.parse((call[2] as RequestInit).body as string) as Record<string, unknown>);
}

// Review of #3260: leaving Settings while its clip was made ready did not stop the greeting.
describe("a voice preview", () => {
  beforeEach(() => { mockPlayers.length = 0; });
  afterEach(() => stopSpeaking());

  it("never starts once stopped while it is made ready", async () => {
    const preview = playVoicePreview("QUJD", "audio/mpeg");
    stopVoicePreview();
    await preview;
    expect(mockPlayers).toHaveLength(0);
  });

  it("stops without cutting off a reply read since", async () => {
    void playVoicePreview("QUJD", "audio/mpeg");
    await flush();
    void speakPlainText("hello", "en-US", { token: "tok", preferCloud: true });
    await flush();
    stopVoicePreview();
    expect(mockPlayers).toHaveLength(2);
    expect(mockPlayers[1].pause).not.toHaveBeenCalled();
  });
});

describe("the read-aloud latency log", () => {
  const build = globalThis as { __DEV__?: boolean };
  let info: jest.SpyInstance;
  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
    mockPlayers.length = 0;
    info = jest.spyOn(console, "info").mockImplementation(() => undefined);
  });
  afterEach(() => {
    stopSpeaking();
    jest.clearAllTimers();
    jest.useRealTimers();
    info.mockRestore();
    delete build.__DEV__;
  });

  async function playOneClip(): Promise<void> {
    const speaking = speakPlainText("hello", "en-US", { token: "tok", preferCloud: true });
    await flush();
    mockPlayers[0].emit({ playing: true });
    mockPlayers[0].emit({ didJustFinish: true });
    await speaking;
  }

  it("logs each stage in a development build", async () => {
    build.__DEV__ = true;
    await playOneClip();
    const stages = info.mock.calls.filter(([tag]) => tag === "[tts-latency]").map(([, entry]) => entry.stage);
    expect(stages).toEqual(expect.arrayContaining(["tap", "lead_request", "speech_started"]));
  });

  it("logs nothing in a release build", async () => {
    build.__DEV__ = false;
    await playOneClip();
    expect(info).not.toHaveBeenCalled();
  });
});

describe("cloud read-aloud lifetime", () => {
  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
    mockPlayers.length = 0;
  });
  afterEach(() => {
    stopSpeaking();
    jest.clearAllTimers();
    jest.useRealTimers();
  });

  it("releases each clip's player and cache file when the clip ends", async () => {
    const speaking = speakPlainText("hello", "en-US", { token: "tok", preferCloud: true });
    await flush();
    expect(mockPlayers).toHaveLength(1);
    const [player] = mockPlayers;
    player.emit({ playing: true });
    player.emit({ didJustFinish: true });
    await expect(speaking).resolves.toEqual({ ok: true });
    // A finished player kept the audio session in playback until the next
    // tap, and every clip left a recall-tts-*.mp3 behind in the cache.
    expect(player.remove).toHaveBeenCalledTimes(1);
    const path = jest.mocked(writeAsStringAsync).mock.calls[0]?.[0];
    expect(path).toMatch(/^file:\/\/\/cache\/recall-tts-\d+\.mp3$/);
    expect(deleteAsync).toHaveBeenCalledWith(path, { idempotent: true });
  });

  it("stops reading, instead of starting the next clip, when the app goes to the background", async () => {
    const speaking = speakPlainText("first|second", "en-US", { token: "tok", preferCloud: true });
    await flush();
    expect(mockPlayers).toHaveLength(1);
    const [first] = mockPlayers;
    first.emit({ playing: true });

    for (const handler of [...mockAppStateHandlers]) handler("background");
    // expo-audio pauses players natively in the background. The queue read
    // that pause as the end of the clip and played the next one.
    first.playing = false;
    first.emit({ playing: false });
    await flush();
    jest.advanceTimersByTime(1_000);
    await flush();

    expect(mockPlayers).toHaveLength(1);
    expect(first.remove).toHaveBeenCalled();
    await expect(speaking).resolves.toEqual({ ok: true });
  });

  it("keeps reading across an inactive blip", async () => {
    const speaking = speakPlainText("first|second", "en-US", { token: "tok", preferCloud: true });
    await flush();
    const [first] = mockPlayers;
    first.emit({ playing: true });
    for (const handler of [...mockAppStateHandlers]) handler("inactive");
    expect(first.remove).not.toHaveBeenCalled();
    first.emit({ didJustFinish: true });
    await flush();
    expect(mockPlayers).toHaveLength(2);
    mockPlayers[1].emit({ didJustFinish: true });
    await expect(speaking).resolves.toEqual({ ok: true });
  });
});

describe("the on-device voice switch", () => {
  const { requestRaw } = jest.requireMock<{ requestRaw: jest.Mock }>("@/lib/api/client");
  const { speak } = jest.requireMock<{ speak: jest.Mock }>("expo-speech");

  beforeEach(() => {
    jest.clearAllMocks();
    mockPlayers.length = 0;
  });
  afterEach(() => {
    stopSpeaking();
  });

  it("reads with the phone's voice, at its normal speed, with no connection", async () => {
    requestRaw.mockRejectedValueOnce(new TypeError("Network request failed"));
    void speakPlainText("hello", "en-US", { token: "tok", preferCloud: true });
    await flush();
    // There is no speed setting (owner, 2026-12-06).
    expect(speak).toHaveBeenCalledWith("hello", expect.objectContaining({ rate: 0.92 }));
  });

  it("uses the cloud voice for a paid user, at its own speed", async () => {
    void speakPlainText("hello", "en-US", { token: "tok", preferCloud: true });
    await flush();
    expect(requestRaw).toHaveBeenCalled();
    expect(speak).not.toHaveBeenCalled();
    expect(mockPlayers.length).toBeGreaterThan(0);
    for (const player of mockPlayers) expect(player.setPlaybackRate).not.toHaveBeenCalled();
  });
});

describe("the read-aloud player", () => {
  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
    mockPlayers.length = 0;
  });
  afterEach(() => {
    stopReadingAloud();
    jest.clearAllTimers();
    jest.useRealTimers();
    const { requestRaw } = jest.requireMock<{ requestRaw: jest.Mock }>("@/lib/api/client");
    requestRaw.mockReset();
    requestRaw.mockImplementation(async () => ok("QUJD"));
  });

  it("holds a paused clip, rather than taking it for finished, and plays on after resume", async () => {
    const reading = readReplyAloud("m1", "first|second", "en-US", { token: "tok", preferCloud: true });
    expect(readAloudSession.get()).toMatchObject({ messageId: "m1", phase: "preparing" });
    await flush();
    expect(readAloudSession.get()).toMatchObject({ phase: "playing", canPause: true, progress: 0 });
    const [first] = mockPlayers;
    first.emit({ playing: true, currentTime: 1, duration: 2 });
    // Two clips: halfway through the first is a quarter of the reply.
    expect(readAloudSession.get()?.progress).toBe(0.25);

    pauseReadAloud();
    expect(first.pause).toHaveBeenCalled();
    first.playing = false;
    first.emit({ playing: false });
    await flush();
    jest.advanceTimersByTime(1_000);
    await flush();
    // The pause stopped the clip; the queue did not read that as its end.
    expect(mockPlayers).toHaveLength(1);
    expect(readAloudSession.get()?.phase).toBe("paused");

    resumeReadAloud();
    expect(first.play).toHaveBeenCalledTimes(2);
    expect(readAloudSession.get()?.phase).toBe("playing");
    first.emit({ didJustFinish: true });
    await flush();
    expect(mockPlayers).toHaveLength(2);
    mockPlayers[1].emit({ didJustFinish: true });
    await expect(reading).resolves.toEqual({ ok: true });
    expect(readAloudSession.get()).toBeNull();
  });

  it("cancels the next clip's download on Stop, and the cancel is no failure", async () => {
    const { requestRaw } = jest.requireMock<{ requestRaw: jest.Mock }>("@/lib/api/client");
    const signals: AbortSignal[] = [];
    // The lead downloads; the clip after it waits until Stop cancels it, then rejects as the
    // API client rejects a cancel. Nothing awaited that download: its rejection went unhandled.
    requestRaw
      .mockImplementationOnce(async () => ({
        ok: true,
        json: async () => ({ audio_base64: "QUJD", content_type: "audio/mpeg" }),
      }))
      .mockImplementationOnce(
        (_path: string, _token: string, init: RequestInit) =>
          new Promise((_resolve, reject) => {
            if (init.signal) signals.push(init.signal);
            init.signal?.addEventListener("abort", () =>
              reject(Object.assign(new Error("Request canceled"), { name: "AbortError" })),
            );
          }),
      );
    const reading = readReplyAloud("m1", "lead|rest", "en-US", { token: "tok", preferCloud: true });
    await flush();
    mockPlayers[0].emit({ playing: true });
    expect(signals).toHaveLength(1);

    stopReadingAloud();
    await flush();

    expect(signals[0]?.aborted).toBe(true);
    await expect(reading).resolves.toEqual({ ok: true });
  });

  it("stops, never in the phone's voice, when a later clip's download runs out of time", async () => {
    const { requestRaw } = jest.requireMock<{ requestRaw: jest.Mock }>("@/lib/api/client");
    const { speak } = jest.requireMock<{ speak: jest.Mock }>("expo-speech");
    const info = jest.spyOn(console, "info").mockImplementation(() => {});
    // The lead downloads; every later request reaches its own deadline (an AbortError, the
    // reading's signal untouched). Taken for a Stop, the reading ended silently mid-reply.
    requestRaw
      .mockImplementationOnce(async () => ok("QUJD"))
      .mockImplementation(async () => {
        throw Object.assign(new Error("Request canceled"), { name: "AbortError" });
      });
    const reading = readReplyAloud("m1", "lead|timed out", "en-US", { token: "tok", preferCloud: true });
    await flush();
    mockPlayers[0].emit({ didJustFinish: true });
    await flush();

    // The phone's voice read the rest in another voice and speed: now the reading stops there.
    await expect(reading).resolves.toEqual({ ok: false, reason: "cut", resume: expect.objectContaining({ chunk: 1 }) });
    expect(speak).not.toHaveBeenCalled();
    expect(readAloudSession.get()).toBeNull();
    info.mockRestore();
  });

  // A later clip refused (the day's limit, a 502) ended the reading as done after its first
  // sentence, then the phone's voice read the rest: another voice and speed mid-reply.
  it.each([true, false])("a later clip refused twice stops the reading there (preferCloud %s)", async (preferCloud) => {
    const { requestRaw } = jest.requireMock<{ requestRaw: jest.Mock }>("@/lib/api/client");
    const { speak } = jest.requireMock<{ speak: jest.Mock }>("expo-speech");
    // The lead plays; the clip after it is refused when fetched ahead, when reached and again.
    requestRaw
      .mockImplementationOnce(async () => ok("QUJD"))
      .mockImplementation(async () => ({ ok: false, status: 502, json: async () => ({}) }));
    const rest = `refused rest ${preferCloud}`;
    const reading = readReplyAloud("m1", `lead|${rest}`, "en-US", { token: "tok", preferCloud });
    await flush();
    mockPlayers[0].emit({ didJustFinish: true });
    await flush();

    const result = await reading;
    expect(result).toMatchObject({ ok: false, reason: "cut", resume: { chunk: 1 } });
    expect(speak).not.toHaveBeenCalled();
    expect(mockPlayers).toHaveLength(1);
    // Fetched ahead, asked on reaching it, and asked once more: then the reading stops.
    expect(bodies(requestRaw).filter((body) => body.text === rest)).toHaveLength(3);
  });

  it("plays a later clip asked for once more after it failed", async () => {
    const { requestRaw } = jest.requireMock<{ requestRaw: jest.Mock }>("@/lib/api/client");
    const refused = async () => ({ ok: false, status: 502, json: async () => ({}) });
    requestRaw
      .mockImplementationOnce(async () => ok("QUJD"))
      .mockImplementationOnce(refused)
      .mockImplementationOnce(refused)
      .mockImplementationOnce(async () => ok("UkVTVA"));
    const reading = readReplyAloud("m1", "lead|asked again", "en-US", { token: "tok", preferCloud: true });
    await flush();
    mockPlayers[0].emit({ didJustFinish: true });
    await flush();
    expect(mockPlayers).toHaveLength(2);
    mockPlayers[1].emit({ didJustFinish: true });
    await expect(reading).resolves.toEqual({ ok: true });
  });

  // Too many clips this minute (`speech_rate_limited`, server modules/speech/gates.py) is a
  // wait-a-moment refusal, never the day's budget (that one is `device_voice`, below): the
  // reading stops at the clip, and Retry goes on from it (review of #2834: Listen again read,
  // and billed, the whole reply). Another refusal is the same on every ask: no Retry.
  it.each([
    [429, '{"detail":{"code":"speech_rate_limited"}}', { ok: false, reason: "rate_limited", resume: expect.objectContaining({ chunk: 1 }) }],
    [429, "{}", { ok: false, reason: "rate_limited", resume: expect.objectContaining({ chunk: 1 }) }],
    [403, "{}", { ok: false, reason: "refused" }],
  ])("stops at a later clip the server refused (%i %s), asked once", async (status, body, outcome) => {
    const { requestRaw } = jest.requireMock<{ requestRaw: jest.Mock }>("@/lib/api/client");
    requestRaw
      .mockImplementationOnce(async () => ok("QUJD"))
      .mockImplementation(async () => ({ ok: false, status, text: async () => body, json: async () => JSON.parse(body) }));
    const rest = `refused rest ${status} ${outcome.reason} ${body.length}`;
    const reading = readReplyAloud("m1", `lead|${rest}`, "en-US", { token: "tok", preferCloud: true });
    await flush();
    mockPlayers[0].emit({ didJustFinish: true });
    await expect(reading).resolves.toEqual(outcome);
    expect(bodies(requestRaw).filter((body) => body.text === rest)).toHaveLength(1);
  });

  // Past the day's natural voice (Pro: 100,000 characters), a spend limit or voice paused, the
  // phone's own voice reads, once it is said why: the whole reply, or the rest of it.
  it.each([
    ["read_aloud_limit", 0, "first part second part"],
    ["user_spend_cap", 0, "first part second part"],
    ["voice_spend_cap", 0, "first part second part"],
    ["read_aloud_limit", 1, "second part"],
  ])("a %s refusal at clip %i hands the reading to the phone's voice", async (code, at, spoken) => {
    const { requestRaw } = jest.requireMock<{ requestRaw: jest.Mock }>("@/lib/api/client");
    const { speak } = jest.requireMock<{ speak: jest.Mock }>("expo-speech");
    speak.mockImplementationOnce((_text: string, options: { onDone: () => void }) => options.onDone());
    const refused = async () => ({
      ok: false,
      status: 429,
      text: async () => JSON.stringify({ detail: { code, message: "used" } }),
    });
    if (at > 0) requestRaw.mockImplementationOnce(async () => ok("QUJD"));
    requestRaw.mockImplementation(refused);
    const onDeviceVoice = jest.fn();
    const reading = readReplyAloud("m1", "first part|second part", "en-US", {
      token: "tok",
      preferCloud: true,
      onDeviceVoice,
    });
    await flush();
    if (at > 0) {
      mockPlayers[0].emit({ didJustFinish: true });
      await flush();
    }
    await expect(reading).resolves.toEqual({ ok: true });
    expect(onDeviceVoice).toHaveBeenCalledTimes(1);
    expect(speak).toHaveBeenCalledTimes(1);
    expect(speak).toHaveBeenCalledWith(spoken, expect.anything());
  });

  it("reads the whole reply once in the phone's voice when no cloud clip could play", async () => {
    const { requestRaw } = jest.requireMock<{ requestRaw: jest.Mock }>("@/lib/api/client");
    const { speak } = jest.requireMock<{ speak: jest.Mock }>("expo-speech");
    speak.mockImplementationOnce((_text: string, options: { onDone: () => void }) => options.onDone());
    requestRaw.mockImplementation(async () => {
      throw new TypeError("Network request failed");
    });
    const reading = readReplyAloud("m1", "lead never came|rest", "en-US", { token: "tok", preferCloud: true });
    await flush();
    await expect(reading).resolves.toEqual({ ok: true });
    expect(speak).toHaveBeenCalledTimes(1);
    expect(speak).toHaveBeenCalledWith("lead never came|rest", expect.anything());
    expect(mockPlayers).toHaveLength(0);
  });

  // The Simulator's audio output failed to open: the player sat at 0:00, "playing", for five
  // minutes (the owner, 2026-12-13). A clip that never moves fails, and the phone's voice reads.
  it("reads in the phone's voice when the first clip never starts", async () => {
    const { speak } = jest.requireMock<{ speak: jest.Mock }>("expo-speech");
    let heardBefore: number | undefined;
    speak.mockImplementationOnce((_text: string, options: { onDone: () => void }) => {
      heardBefore = readAloudSession.get()?.elapsedMs;
      options.onDone();
    });
    const reading = readReplyAloud("m1", "first|second", "en-US", { token: "tok", preferCloud: true });
    await flush();
    expect(mockPlayers).toHaveLength(1);
    // The stalled player says it is playing, at 0:00, and never moves; it knows its length.
    mockPlayers[0].playing = true;
    mockPlayers[0].emit({ playing: true, currentTime: 0, duration: 5 });
    for (let step = 0; step < 12; step += 1) {
      jest.advanceTimersByTime(500);
      await flush();
    }
    // The phone's voice counts from 0:00, not from the 5 s never heard (review 2 of #3043).
    await expect(reading).resolves.toEqual({ ok: true });
    expect(heardBefore).toBe(0);
    expect(speak).toHaveBeenCalledWith("first|second", expect.anything());
    expect(mockPlayers[0].remove).toHaveBeenCalled();
  });

  // A pause starts the wait for the clip over (review of #3043): a clip that sat at 0:00 for
  // 3.5 s, then was paused and resumed, gets its full 4 s again.
  it("gives a clip paused before it started its full time to start after resume", async () => {
    const { speak } = jest.requireMock<{ speak: jest.Mock }>("expo-speech");
    speak.mockClear();
    const reading = readReplyAloud("m1", "first", "en-US", { token: "tok", preferCloud: true });
    await flush();
    const [first] = mockPlayers;
    first.playing = true;
    first.emit({ playing: true, currentTime: 0 });
    for (let step = 0; step < 7; step += 1) {
      jest.advanceTimersByTime(500);
      await flush();
    }
    pauseReadAloud();
    first.playing = false;
    jest.advanceTimersByTime(60_000);
    await flush();
    resumeReadAloud();
    first.playing = true;
    for (let step = 0; step < 6; step += 1) {
      jest.advanceTimersByTime(500);
      await flush();
    }
    // 3 s after resume, still waiting: no fallback yet.
    expect(speak).not.toHaveBeenCalled();
    first.emit({ playing: true, currentTime: 1 });
    first.emit({ didJustFinish: true });
    await expect(reading).resolves.toEqual({ ok: true });
    expect(speak).not.toHaveBeenCalled();
  });

  // A stale plan (a Pro that lapsed elsewhere): the phone's voice still reads, and the account is
  // read again. It fell back silently and kept asking for a voice the plan lacks.
  it("reads in the phone's voice and asks for the account again when the plan has no natural voice", async () => {
    const { requestRaw } = jest.requireMock<{ requestRaw: jest.Mock }>("@/lib/api/client");
    const { speak } = jest.requireMock<{ speak: jest.Mock }>("expo-speech");
    speak.mockImplementationOnce((_text: string, options: { onDone: () => void }) => options.onDone());
    requestRaw.mockImplementation(async () => ({
      ok: false,
      status: 403,
      text: async () => JSON.stringify({ detail: { code: "not_in_plan", message: "Not in your plan" } }),
      json: async () => ({ detail: { code: "not_in_plan", message: "Not in your plan" } }),
    }));
    const onPlanRefused = jest.fn();
    const reading = readReplyAloud("m1", "lapsed plan lead|rest", "en-US", { token: "tok", preferCloud: true, onPlanRefused });
    await flush();
    await expect(reading).resolves.toEqual({ ok: true });
    expect(onPlanRefused).toHaveBeenCalledTimes(1);
    expect(speak).toHaveBeenCalledWith("lapsed plan lead|rest", expect.anything());
  });

  it("sends the lead's voice with every later clip, and a backup the server names", async () => {
    const { requestRaw } = jest.requireMock<{ requestRaw: jest.Mock }>("@/lib/api/client");
    const kokoro = { alias: "speech-tts-kokoro-model", language: "en" };
    const backup = { alias: "speech-tts-gemini-lite-model", language: "en" };
    requestRaw
      .mockImplementationOnce(async () => ok("QUJD", { lead_hash: "h1", reading: kokoro }))
      .mockImplementationOnce(async () => ok("QUJD", { reading: backup }))
      .mockImplementationOnce(async () => ok("QUJD", { reading: backup }));
    const reading = readReplyAloud("m1", "voice lead|voice two|voice three", "en-US", { token: "tok", preferCloud: true });
    await flush();
    mockPlayers[0].emit({ didJustFinish: true });
    await flush();
    mockPlayers[1].emit({ didJustFinish: true });
    await flush();
    mockPlayers[2].emit({ didJustFinish: true });
    await expect(reading).resolves.toEqual({ ok: true });
    const [lead, two, three] = bodies(requestRaw);
    expect(lead).toMatchObject({ part: "lead" });
    expect(lead.reading).toBeUndefined();
    expect(two).toMatchObject({ part: "rest", lead_hash: "h1", reading: kokoro });
    // Kokoro failed twice on clip two and tts-1 played it: the rest of the reading stays there.
    expect(three).toMatchObject({ part: "rest", lead_hash: "h1", reading: backup });
  });

  it("goes on from the first unread clip on Retry, in the reading's voice, never from the start", async () => {
    const { requestRaw } = jest.requireMock<{ requestRaw: jest.Mock }>("@/lib/api/client");
    const kokoro = { alias: "speech-tts-kokoro-model", language: "en" };
    const refused = async () => ({ ok: false, status: 502, json: async () => ({}) });
    requestRaw
      .mockImplementationOnce(async () => ok("QUJD", { lead_hash: "h2", reading: kokoro }))
      .mockImplementationOnce(async () => ok("QUJD", { reading: kokoro }))
      .mockImplementationOnce(refused)
      .mockImplementationOnce(refused)
      .mockImplementationOnce(refused);
    const text = "retry lead|retry two|retry three|retry four";
    const first = readReplyAloud("m1", text, "en-US", { token: "tok", preferCloud: true });
    await flush();
    mockPlayers[0].emit({ didJustFinish: true });
    await flush();
    mockPlayers[1].emit({ didJustFinish: true });
    await flush();
    const result = await first;
    expect(result).toMatchObject({ ok: false, reason: "cut", resume: { chunk: 2, leadHash: "h2", reading: kokoro } });
    if (result.ok || result.reason !== "cut") throw new Error("not cut");

    // Another reply is read in between: its clips replace this reply's kept ones.
    requestRaw.mockImplementationOnce(async () => ok("QUJD"));
    const other = readReplyAloud("m2", "another reply", "en-US", { token: "tok", preferCloud: true });
    await flush();
    mockPlayers[2].emit({ didJustFinish: true });
    await expect(other).resolves.toEqual({ ok: true });

    requestRaw.mockClear();
    requestRaw.mockImplementation(async () => ok("QUJD", { reading: kokoro }));
    const again = readReplyAloud("m1", text, "en-US", { token: "tok", preferCloud: true, resume: result.resume });
    await flush();
    // The bar counts from the clip it went on from, as the time does (from 0:00).
    expect(readAloudSession.get()).toMatchObject({ messageId: "m1", progress: 0, elapsedMs: 0 });
    mockPlayers[3].emit({ didJustFinish: true });
    await flush();
    mockPlayers[4].emit({ didJustFinish: true });
    await expect(again).resolves.toEqual({ ok: true });
    // Only the clips not heard, as rest clips of the same reading, in its voice.
    expect(bodies(requestRaw).map((body) => [body.text, body.part, body.lead_hash, body.reading])).toEqual([
      ["retry three", "rest", "h2", kokoro],
      ["retry four", "rest", "h2", kokoro],
    ]);
  });

  it("closes the player and ends the reading on Stop", async () => {
    const reading = readReplyAloud("m1", "first|second", "en-US", { token: "tok", preferCloud: true });
    await flush();
    mockPlayers[0].emit({ playing: true });
    stopReadingAloud();
    expect(readAloudSession.get()).toBeNull();
    await expect(reading).resolves.toEqual({ ok: true });
    expect(mockPlayers[0].remove).toHaveBeenCalled();
  });

  it("keeps the player of the reply read next when the one before ends", async () => {
    const firstReading = readReplyAloud("m1", "one", "en-US", { token: "tok", preferCloud: true });
    await flush();
    const secondReading = readReplyAloud("m2", "two", "en-US", { token: "tok", preferCloud: true });
    await expect(firstReading).resolves.toEqual({ ok: true });
    expect(readAloudSession.get()?.messageId).toBe("m2");
    await flush();
    mockPlayers[mockPlayers.length - 1].emit({ didJustFinish: true });
    await expect(secondReading).resolves.toEqual({ ok: true });
  });
});
