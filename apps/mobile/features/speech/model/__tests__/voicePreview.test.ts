import { dropPendingPreview, previewVoice, resetVoicePreviewsForTest } from "@/features/speech/model/voicePreview";

const mockVoicePreview = jest.fn();
const mockPlay = jest.fn();

jest.mock("@/features/speech/api", () => ({
  speechApi: { voicePreview: (...args: unknown[]) => mockVoicePreview(...args) },
}));
jest.mock("@/features/speech/model/pronunciation", () => ({
  playVoicePreview: (...args: unknown[]) => mockPlay(...args),
  stopVoicePreview: () => {},
}));

beforeEach(() => {
  jest.clearAllMocks();
  resetVoicePreviewsForTest();
  mockVoicePreview.mockResolvedValue({ audio_base64: "SUQz", content_type: "audio/mpeg" });
  mockPlay.mockResolvedValue({ ok: true });
});

it("asks for a voice's clip once and plays it on every pick", async () => {
  expect(await previewVoice("tok", "af_heart", "en")).toBe(true);
  expect(await previewVoice("tok", "af_heart", "en")).toBe(true);
  expect(mockVoicePreview).toHaveBeenCalledTimes(1);
  expect(mockVoicePreview).toHaveBeenCalledWith("tok", "af_heart");
  expect(mockPlay).toHaveBeenCalledTimes(2);
  expect(mockPlay).toHaveBeenCalledWith("SUQz", "audio/mpeg");
});

it("keeps a clip per voice and app language", async () => {
  await previewVoice("tok", "af_heart", "en");
  await previewVoice("tok", "af_heart", "fr");
  await previewVoice("tok", "kore", "ru");
  expect(mockVoicePreview).toHaveBeenCalledTimes(3);
});

it("plays nothing, and keeps nothing, when the server has no clip", async () => {
  mockVoicePreview.mockRejectedValueOnce(new Error("502"));
  expect(await previewVoice("tok", "af_heart", "en")).toBe(false);
  expect(mockPlay).not.toHaveBeenCalled();
  expect(await previewVoice("tok", "af_heart", "en")).toBe(true);
  expect(mockVoicePreview).toHaveBeenCalledTimes(2);
});

it("plays only the latest pick when an earlier pick's clip arrives after it", async () => {
  let answerA: (clip: unknown) => void = () => undefined;
  mockVoicePreview.mockImplementation((_token: string, voice: string) =>
    voice === "voice_a"
      ? new Promise((resolve) => { answerA = resolve; })
      : Promise.resolve({ audio_base64: "QkJC", content_type: "audio/mpeg" }));
  const first = previewVoice("tok", "voice_a", "en");
  expect(await previewVoice("tok", "voice_b", "en")).toBe(true);
  answerA({ audio_base64: "QUFB", content_type: "audio/mpeg" });
  expect(await first).toBe(false);
  expect(mockPlay.mock.calls).toEqual([["QkJC", "audio/mpeg"]]);
  // Its clip is kept: picked again, it plays at once.
  expect(await previewVoice("tok", "voice_a", "en")).toBe(true);
  expect(mockVoicePreview).toHaveBeenCalledTimes(2);
});

it("plays nothing when Settings is left while the clip is on its way", async () => {
  let answer: (clip: unknown) => void = () => undefined;
  mockVoicePreview.mockReturnValueOnce(new Promise((resolve) => { answer = resolve; }));
  const preview = previewVoice("tok", "af_heart", "en");
  dropPendingPreview();
  answer({ audio_base64: "SUQz", content_type: "audio/mpeg" });
  expect(await preview).toBe(false);
  expect(mockPlay).not.toHaveBeenCalled();
});
