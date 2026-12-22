import { createLiveTake, landTake, takeText, type LiveTakeHost } from "@/features/speech/model/liveTake";

jest.mock("@/lib/api", () => ({ transcribeSpeech: jest.fn() }));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));
jest.mock("@/lib/speech/voiceAudio", () => ({ deleteVoiceRecording: jest.fn(), VOICE_MAX_RECORDING_MS: 60_000 }));
const mockStartLiveDictation = jest.fn();
jest.mock("@/features/speech/model/liveDictation", () => ({
  isLiveDictationAvailable: () => true,
  startLiveDictation: (...args: unknown[]) => mockStartLiveDictation(...args),
}));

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

  // A stretch of speech the call heard failed with no words: words were lost, not silence, as a
  // dropped call says (review of #3193).
  it("says the words could not be read when the call heard speech and lost it", () => {
    const { fake, onTranscript, say } = host();
    expect(landTake(fake, { text: "" }, { text: "", complete: false, heard: true })).toBeNull();
    expect(onTranscript).not.toHaveBeenCalled();
    expect(say.mock.calls).toEqual([["chat.voice_transcribe_failed"]]);
  });

  // Nothing said, and the stop's answer missed its wait on a slow link: still silence.
  it("says nothing was heard when the stop went unanswered and no speech reached the call", () => {
    const { fake, say } = host();
    expect(landTake(fake, { text: "" }, { text: "", complete: false, heard: false })).toBeNull();
    expect(say.mock.calls).toEqual([["chat.voice_transcribe_empty"]]);
  });
});

// The tap's recording and the call both hear the 100 ms handoff; each transcriber may finish a
// half-heard word from what surrounds it (voice review, 2026-12-21).
describe("takeText", () => {
  it.each([
    ["a word both heard", "I want", "want two", "I want two"],
    ["one written with its punctuation and case", "Remind me to call", "Call, mum tonight", "Remind me to call, mum tonight"],
    ["a word the cut recording closed", "I want.", "want two tickets", "I want two tickets"],
    ["two words the cut recording closed", "Remind me to call.", "to call mum", "Remind me to call mum"],
    ["a word that ends the sentence in the call", "I want it now", "now. Thanks", "I want it now. Thanks"],
    ["two words both heard", "what is the", "is the time", "what is the time"],
    ["Amharic words both heard", "ሰላም እንዴት", "እንዴት ነህ", "ሰላም እንዴት ነህ"],
    ["a word in quotes on one side", "she said “hello", "hello” to me", "she said “hello” to me"],
    ["a word the call opens a quote on", "she said hello", "“hello” to me", "she said “hello” to me"],
    ["a word the call opens a question on", "Hola qué", "¿qué hora es?", "Hola ¿qué hora es?"],
    ["a Hindi word with its full stop", "मैं घर", "घर। फिर", "मैं घर। फिर"],
    ["the second of two words the call opens a question on", "Oye dime qué", "dime ¿qué hora es?", "Oye dime ¿qué hora es?"],
    ["a word whose quote the recording closed", "she said “hello”", "hello to me", "she said “hello” to me"],
    ["a French word ended apart", "Je veux venir ?", "venir demain", "Je veux venir demain"],
    ["a French word quoted apart", "il a dit « oui", "oui » et puis", "il a dit « oui » et puis"],
  ])("says %s once", (_name, preRoll, live, said) => {
    expect(takeText(preRoll, live, true)).toBe(said);
  });

  // A mark written apart (French) is no word: two of them are never the same word said twice.
  it.each([
    ["a question, then a quote", "Tu viens ?", "« Oui » dit-il", "Tu viens ? « Oui » dit-il"],
    ["a question, then a question", "Tu viens ?", "? Oui", "Tu viens ? ? Oui"],
  ])("keeps %s, the user's marks in place", (_name, preRoll, live, said) => {
    expect(takeText(preRoll, live, true)).toBe(said);
  });

  // The handoff waits for a pause: a word repeated across a quiet seam was said twice.
  it.each([
    ["a word said again after a pause", "No.", "No, that's wrong.", "No. No, that's wrong."],
    ["two words said again", "very very", "very very cold", "very very very very cold"],
  ])("keeps %s at a quiet seam", (_name, preRoll, live, said) => {
    expect(takeText(preRoll, live)).toBe(said);
  });

  it.each([
    ["no overlap", "I want", "two tickets", "I want two tickets"],
    ["a repetition inside the call's words", "I said", "no no no", "I said no no no"],
    ["only the recording", "  Hello there ", "", "Hello there"],
    ["only the call", "", " Hello there", "Hello there"],
    ["two numbers apart by a decimal point", "the values are 15", "1.5 and 2", "the values are 15 1.5 and 2"],
    ["a name and its sign", "I code in C", "C++ mostly", "I code in C C++ mostly"],
  ])("joins %s as said, even at a seam cut mid-sound", (_name, preRoll, live, said) => {
    expect(takeText(preRoll, live, true)).toBe(said);
  });
});

// The handoff waits for a pause; a word said again across a quiet seam is the user's own, and
// only a seam that found none and cut the speech says the shared word once (review of #3198).
describe("a whole take", () => {
  afterEach(() => jest.useRealTimers());

  it.each([
    ["a pause", true, "No. No, that's wrong."],
    ["no pause, the speech cut", false, "No, that's wrong."],
  ])("joins the recording's words and the call's at a seam found at %s", async (_name, quiet, said) => {
    jest.useFakeTimers();
    jest.requireMock<{ transcribeSpeech: jest.Mock }>("@/lib/api").transcribeSpeech.mockResolvedValueOnce("No.");
    mockStartLiveDictation.mockResolvedValueOnce({
      callId: "c1",
      maxMs: 60_000,
      unmute: jest.fn(),
      closed: Promise.resolve(),
      finish: async () => ({ text: "No, that's wrong.", complete: true }),
      cancel: jest.fn(),
    });
    const onTranscript = jest.fn();
    const take = createLiveTake({
      token: () => "token",
      setRecording: jest.fn(),
      setTranscribing: jest.fn(),
      setLevel: jest.fn(),
      onTranscript,
      say: jest.fn(),
      sayRefusal: jest.fn(),
      dropRecording: jest.fn(),
      meter: () => ({ quiet, db: quiet ? -60 : -20 }),
      handOff: () => ({ heardSpeech: true, file: Promise.resolve("file:///take.m4a") }),
      releaseAudio: jest.fn(),
    });
    const started = take.start();
    await jest.advanceTimersByTimeAsync(2_000);
    await started;
    const finished = take.finish();
    await jest.advanceTimersByTimeAsync(100);
    await finished;
    expect(onTranscript).toHaveBeenCalledWith(said, { cut: false });
  });
});
