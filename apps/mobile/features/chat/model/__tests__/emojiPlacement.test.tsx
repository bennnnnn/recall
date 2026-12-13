import cases from "../../../../../../docs/fixtures/emoji_placement_cases.json";
import { placeEmoji, placeLiveEmoji } from "@/features/chat/model/emojiPlacement";
import * as fenceScan from "@/lib/fence/scan";

// The server's finalize pass reads the same cases (test_emoji_placement.py): what
// streams is what will be saved, so nothing changes when the reply settles. A .tsx
// test runs under the React Native Babel transform, as the app does: it once rewrote a
// u-flag emoji class into one that matched nothing, which the plain project missed.
// A case marked `homework` is a reply the server said takes no emoji (its `composing`
// status): the phone is told, never reads the message for it.
const everyday = cases.filter((c) => !("homework" in c && c.homework));
const homework = cases.filter((c) => "homework" in c && c.homework);

describe("placeEmoji, the twin of the server's emoji pass", () => {
  it.each(everyday.map((c) => [c.name, c] as const))("%s", (_name, c) => {
    expect(placeEmoji(c.text, c.level, c.user_wrote_emoji)).toBe(c.expected);
  });

  it.each(homework.map((c) => [c.name, c] as const))("%s, told by the server", (_name, c) => {
    expect(placeLiveEmoji(c.text, c.level, "hi", true)).toBe(c.expected);
  });
});

describe("a reply the server says takes no emoji", () => {
  it("streams with none, at every setting, as it will be saved", () => {
    const text = "## 🔥 Heat\n- ⚡ **Energy** moves from hot to cold 🌡️";
    for (const level of ["off", "some", "more"]) {
      for (let end = 1; end <= text.length; end += 3) {
        const draft = text.slice(0, end);
        expect(placeLiveEmoji(draft, level, "hi", true)).toBe(placeEmoji(draft, "off", false));
      }
    }
  });

  it("keeps the setting when the server said nothing", () => {
    expect(placeLiveEmoji("## 🔥 Heat", "more", "hi")).toBe("## 🔥 Heat");
  });
});

describe("placeLiveEmoji", () => {
  it("drops a greeting's wave at A few while it streams", () => {
    expect(placeLiveEmoji("Hey bini 👋", "some", "hi")).toBe("Hey bini");
  });

  it("keeps it at None when the user waved first", () => {
    expect(placeLiveEmoji("Hey bini 👋", "off", "hi 👋")).toBe("Hey bini 👋");
  });

  it("places every flush of a growing draft as placing the whole draft does (audit MX-4)", () => {
    const fenced = "Steps 🧠\n\n```js\nconst x = \"🚀 go\";\n```\n\n## 🎯 Goal\n- 🔥 **Fast** wins 🎉\n| a 🌟 | b |\n";
    const drafts = [
      ...everyday.map((c) => [c.text, c.level, c.user_wrote_emoji ? "hi 👋" : "hi"] as const),
      [`${fenced}Then a line Lesson 2 🎉\n### Lesson 2: Loops 🔁\nmore 😀`, "some", "hi"] as const,
      ["## Today's Lesson\n1. Intro 🎯\n##\nLesson 3 🔁", "some", "hi"] as const,
      [`${fenced}~~~\n\`\`\`\n🚀 inside\n~~~\nafter 🚀 Done`, "off", "hi"] as const,
      // A table's mark arriving after the sentence naming it: the sentence is placed again.
      ["Days marked ✅ are free 🎉 today.\n\n| Mon | ✅ |\n|---|---|\n| Tue | ❌ |\n", "off", "hi"] as const,
      // A cell's run that grows across flushes (⭐ to ⭐⭐) is a new mark of the same count.
      ["| Ease | ⭐⭐ |\n|---|---|\n\nRated ⭐ for ease.\n", "off", "hi"] as const,
      // A flush cut inside a later row's run: its marks are read again when the row ends.
      ["| A | ⭐⭐ |\n|---|---|\n| B | ⭐⭐ |\n\nOne ⭐ means poor.\n", "off", "hi"] as const,
    ];
    for (const [text, level, prior] of drafts) {
      for (const step of [1, 3, 17]) {
        for (let end = 1; end < text.length + step; end += step) {
          const draft = text.slice(0, Math.min(end, text.length));
          const live = placeLiveEmoji(draft, level, prior) ?? "";
          // A draft with no letter yet streams placed (empty), where the saved reply keeps its
          // emoji-only run.
          if (/[\p{L}\p{N}]/u.test(live)) {
            expect(live).toBe(placeEmoji(draft, level, prior.includes("👋")));
          }
        }
      }
    }
  });

  it("never flashes a reply's opening emoji before its words arrive", () => {
    expect(placeLiveEmoji("🌊", "some", "hi")).toBe("");
    expect(placeLiveEmoji("🌊 Water keeps you going", "some", "hi")).toBe("Water keeps you going");
  });

  it("places only a growing draft's new lines on each flush", () => {
    const lines = Array.from({ length: 200 }, (_, i) => `- 🎯 **Step ${i}** done`);
    const first = `${lines.join("\n")}\n`;
    placeLiveEmoji(first, "some", "hi");
    const read = jest.spyOn(fenceScan, "fenceAfterLine");
    const grown = `${first}- 🔥 **Step 200** done\nmore`;
    expect(placeLiveEmoji(grown, "some", "hi")).toBe(placeEmoji(grown, "some", false));
    // The 200 lines placed before are reused: only the new line and the open tail are read.
    expect(read).toHaveBeenCalledTimes(2);
    read.mockRestore();
  });

  it("places a draft again when the emoji setting changes mid-stream", () => {
    const draft = "## 🎯 Goal\nmore 😀";
    expect(placeLiveEmoji(draft, "some", "hi")).toBe(placeEmoji(draft, "some", false));
    expect(placeLiveEmoji(draft, "off", "hi")).toBe(placeEmoji(draft, "off", false));
  });

  it("leaves an empty draft alone", () => {
    expect(placeLiveEmoji(undefined, "some", null)).toBeUndefined();
    expect(placeLiveEmoji("", "some", null)).toBe("");
  });
});

describe("placeEmoji on a long line", () => {
  // Each emoji once searched the whole line kept so far for the word before it: a 16k
  // line of 1,000 emoji took about 139 ms per streaming flush (jest), now under 1 ms.
  it("reads the word before each emoji from the end", () => {
    const line = `Done ${"\u2705 Verified step ".repeat(1000)}`;
    const start = performance.now();
    const placed = placeEmoji(line, "some", false);
    expect(performance.now() - start).toBeLessThan(40);
    expect(placed).toBe(`Done.${" Verified step.".repeat(999)} Verified step`);
  });
});
