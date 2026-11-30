import {
  splitTtsChunks,
  TTS_CLIP_MAX_CHARS,
  TTS_CLIP_MIN_CHARS,
  TTS_LEAD_MAX_CHARS,
  TTS_LEAD_MIN_CHARS,
} from "@/features/speech/model/ttsLead";

/** The reply's lead (its first clip) and what is read after it. */
function splitTtsLead(plain: string): { lead: string; rest: string } {
  const [lead = "", ...rest] = splitTtsChunks(plain);
  return { lead, rest: rest.join(" ") };
}

describe("the lead", () => {
  it("keeps a short reply intact", () => {
    expect(splitTtsLead("Hello there.")).toEqual({
      lead: "Hello there.",
      rest: "",
    });
  });

  it("does not stop after a one-word opener", () => {
    const restBody =
      "Here is a longer explanation that should stay in the lead until we have enough audio to cover the next request. Then this leftover paragraph is fetched only after playback has already started.";
    const { lead, rest } = splitTtsLead(`Sure. ${restBody}`);
    expect(lead.startsWith("Sure.")).toBe(true);
    expect(lead.length).toBeGreaterThanOrEqual(TTS_LEAD_MIN_CHARS);
    expect(rest.length).toBeGreaterThan(0);
  });

  it("stays within the max window", () => {
    const text = `${"alpha ".repeat(40).trim()}. Extra sentence after the cut.`;
    const { lead, rest } = splitTtsLead(text);
    expect(lead.length).toBeLessThanOrEqual(TTS_LEAD_MAX_CHARS);
    expect(rest.length).toBeGreaterThan(0);
  });

  it("treats CJK and Ethiopic sentence marks as boundaries", () => {
    const restBody =
      "Here is a longer explanation that should stay in the lead until we have enough audio to cover the next request. Then this leftover paragraph is fetched only after playback has already started.";
    const { lead } = splitTtsLead(`好的。${restBody}`);
    expect(lead.startsWith("好的。")).toBe(true);
    const amharic = splitTtsLead(`እሺ።${restBody}`);
    expect(amharic.lead.startsWith("እሺ።")).toBe(true);
  });
});

describe("splitTtsChunks", () => {
  it("returns one clip for a short reply", () => {
    expect(splitTtsChunks("Hello there.")).toEqual(["Hello there."]);
  });

  it("splits a long page into short clips", () => {
    const sentence = "This is a complete sentence that should fill a clip window. ";
    const text = sentence.repeat(12).trim();
    const chunks = splitTtsChunks(text);
    expect(chunks.length).toBeGreaterThan(2);
    expect(chunks.join(" ")).toBe(text.split(/\s+/).join(" "));
    expect(chunks.every((chunk) => chunk.length <= TTS_CLIP_MAX_CHARS)).toBe(true);
  });

  // The lead was 120-160 characters: the first sound waited for two or three sentences.
  it("makes the first sentence the lead, so playback starts sooner", () => {
    const first = "Water boils at one hundred degrees Celsius at sea level, as a rule.";
    const rest =
      "At higher altitudes the air pressure is lower, so water boils at a lower temperature. " +
      "That is why pasta takes longer to cook in the mountains than it does by the sea.";
    const chunks = splitTtsChunks(`${first} ${rest}`);
    expect(chunks[0]).toBe(first);
    expect(first.length).toBeGreaterThanOrEqual(TTS_LEAD_MIN_CHARS);
    expect(first.length).toBeLessThan(TTS_CLIP_MIN_CHARS);
    // The clips after it stay long, so a long reply is not a request per sentence.
    expect(chunks.slice(1).every((chunk) => chunk.length >= TTS_CLIP_MIN_CHARS || chunk === chunks.at(-1))).toBe(true);
    expect(chunks.join(" ")).toBe(`${first} ${rest}`);
  });

  it("keeps a one-sentence reply that fits a clip whole, never its last word alone", () => {
    const sentence = `${"The quick brown fox jumps over the lazy dog and ".repeat(2)}then it rests in the warm sun for a long time.`;
    expect(sentence.length).toBeGreaterThan(TTS_LEAD_MAX_CHARS);
    expect(sentence.length).toBeLessThanOrEqual(TTS_CLIP_MAX_CHARS);
    expect(splitTtsChunks(sentence)).toEqual([sentence]);
  });

  it("keeps a short reply with no sentence end in range as one clip", () => {
    const reply = "Here's a quick answer about your trip to Rome tonight, enjoy it! 🎉";
    expect(splitTtsChunks(reply)).toEqual([reply]);
    const unended = "Sure thing, the museum opens at nine and the queue is shortest right then";
    expect(splitTtsChunks(unended)).toEqual([unended]);
  });

  it("keeps a lead of at least the minimum, joining a short opener to the next sentence", () => {
    const chunks = splitTtsChunks(
      "Sure. Here is the answer you asked for, in a sentence or two. And then a little more, " +
        "which goes on for long enough that the whole reply does not fit in a single clip.",
    );
    expect(chunks[0]).toBe("Sure. Here is the answer you asked for, in a sentence or two.");
  });
});
