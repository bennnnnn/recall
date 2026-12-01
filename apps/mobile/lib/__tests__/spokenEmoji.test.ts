/**
 * A reply read aloud says no emoji: docs/fixtures/spoken_emoji_cases.json holds each case, and
 * the API's test (test_spoken_text.py) holds its own strip to the same ones, so the text the
 * phone splits into clips and counts is the text the server gives a voice.
 */
import fixture from "../../../../docs/fixtures/spoken_emoji_cases.json";
import { splitTtsChunks, TTS_LEAD_MIN_CHARS } from "@/features/speech/model/ttsLead";
import { readAloudIsCut, TTS_MAX_CHARS } from "@/features/speech/model/readAloudLength";
import { EMOJI, spokenWithoutEmoji } from "@/lib/emoji";
import { markdownToSpeechText } from "@/lib/markdown/plain";

type Case = { id: string; text: string; spoken: string };
const CASES = (fixture as { cases: Case[] }).cases;

describe("spokenWithoutEmoji", () => {
  it.each(CASES.map((c) => [c.id, c] as const))("%s", (_id, { text, spoken }) => {
    expect(spokenWithoutEmoji(text)).toBe(spoken);
  });

  it("leaves a text with no emoji as it is", () => {
    for (const text of ["", "   ", "\n\n", "x".repeat(5000)]) {
      expect(spokenWithoutEmoji(text)).toBe(text);
    }
  });

  it("takes a long run of emoji out in one cut", () => {
    expect(spokenWithoutEmoji(`Start ${"🎉 ".repeat(2000)}end.`)).toBe("Start end.");
  });
});

describe("read aloud", () => {
  it("says no emoji in a reply's list", () => {
    const reply = "## Your garden\n\n- 🍅 **Tomato**\n- 🎯 Direct hit\n- 📵 No phones\n- 🌀 Spiral";
    const spoken = markdownToSpeechText(reply);
    expect(spoken).not.toMatch(EMOJI);
    expect(spoken).toContain("Tomato");
    expect(spoken).toContain("Spiral");
    expect(spoken).not.toMatch(/ {2}| \n|\n /);
  });

  it("keeps a reply that is only emoji as nothing to read", () => {
    expect(markdownToSpeechText("🎉🎉🎉")).toBe("");
  });

  it("still starts with the first sentence, its stop where the emoji stood", () => {
    const first = "Great job on finishing all of the practice questions for today 🎉.";
    const rest =
      "Next, try 🌱 planting the seeds in the small pots by the window, and water them every morning before school. 🌞 They need light.";
    const chunks = splitTtsChunks(markdownToSpeechText(`${first} ${rest}`));
    expect(chunks[0]).toBe("Great job on finishing all of the practice questions for today.");
    expect(chunks[0]!.length).toBeGreaterThanOrEqual(TTS_LEAD_MIN_CHARS);
    expect(chunks.join(" ")).toBe(
      "Great job on finishing all of the practice questions for today. Next, try planting the seeds in the small pots by the window, and water them every morning before school. They need light.",
    );
  });

  it("counts the length read aloud without the emoji", () => {
    const words = "Word. ".repeat(Math.floor(TTS_MAX_CHARS / 6) - 1);
    expect(readAloudIsCut(`${words}${"🎉".repeat(200)}`)).toBe(false);
  });
});
