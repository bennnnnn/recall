import { landTake, type LiveTakeHost } from "@/features/speech/model/liveTake";

jest.mock("@/lib/api", () => ({ transcribeSpeech: jest.fn() }));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));
jest.mock("@/lib/speech/voiceAudio", () => ({ deleteVoiceRecording: jest.fn(), VOICE_MAX_RECORDING_MS: 60_000 }));

// A release build: the take's dev log stays quiet.
(globalThis as { __DEV__?: boolean }).__DEV__ = false;

// How a stopped take's words reach the composer: whole words go out with Send; words that
// may be missing wait in the draft with a line saying so (voice review, 2026-12-21).
function host() {
  const onTranscript = jest.fn();
  const say = jest.fn();
  const fake = { onTranscript, say, sayRefusal: jest.fn() } as unknown as LiveTakeHost;
  return { fake, onTranscript, say };
}

describe("landTake", () => {
  it("lands a complete take to be sent", () => {
    const { fake, onTranscript, say } = host();
    expect(landTake(fake, { text: "" }, { text: "Meet me at ten", complete: true })).toBe("Meet me at ten");
    expect(onTranscript).toHaveBeenCalledWith("Meet me at ten", { cut: false });
    expect(say).not.toHaveBeenCalled();
  });

  it("keeps a take whose last words never came back final in the draft, and says so", () => {
    const { fake, onTranscript, say } = host();
    landTake(fake, { text: "" }, { text: "Meet me at", complete: false });
    expect(onTranscript).toHaveBeenCalledWith("Meet me at", { cut: true });
    expect(say).toHaveBeenCalledWith("chat.voice_words_missing");
  });

  it("says a lost start once, not also that words are missing", () => {
    const { fake, onTranscript, say } = host();
    landTake(fake, { text: "", error: new Error("upload") }, { text: "at ten", complete: false });
    expect(onTranscript).toHaveBeenCalledWith("at ten", { cut: true });
    expect(say.mock.calls).toEqual([["chat.voice_preroll_failed"]]);
  });

  it("says nothing was heard when the call heard everything and it was silence", () => {
    const { fake, onTranscript, say } = host();
    expect(landTake(fake, { text: "" }, { text: "", complete: true })).toBeNull();
    expect(onTranscript).not.toHaveBeenCalled();
    expect(say.mock.calls).toEqual([["chat.voice_transcribe_empty"]]);
  });

  // Speech whose stretch failed with no words, or a stop never answered: words were lost, not
  // silence, as a dropped call says (review of #3193).
  it("says the words could not be read when the call lost them and none came", () => {
    const { fake, onTranscript, say } = host();
    expect(landTake(fake, { text: "" }, { text: "", complete: false })).toBeNull();
    expect(onTranscript).not.toHaveBeenCalled();
    expect(say.mock.calls).toEqual([["chat.voice_transcribe_failed"]]);
  });
});
