import nameLinks from "../../../../../docs/fixtures/name_links.json";
import { marksAsSaved, nameLines } from "@/lib/markdown/nameLines";
import { preprocessMarkdownForStream } from "@/lib/markdown/preprocessStream";
import { isLinkableName } from "@/lib/markdown/replyLinks";

const URL = "https://www.google.com/maps/search/?api=1&query=OPA";
const NAME_LINK_MARKDOWN = nameLinks.markdown as { id: string; markdown: string; words: string; url: string }[];
const NAMES = nameLinks.names as { words: string; name: boolean }[];

describe("nameLines", () => {
  it.each([
    ["a bold link, a dash", `1. **[OPA!](${URL})** - Greek fare.`, `1. **[OPA!](${URL})**\n\n   Greek fare.`],
    ["an en dash", `1. **[OPA!](${URL})** – Greek fare.`, `1. **[OPA!](${URL})**\n\n   Greek fare.`],
    ["a colon in the bold", `- **[OPA!](${URL}):** Greek fare.`, `- **[OPA!](${URL}):**\n\n  Greek fare.`],
    ["bold inside the link", `2. [**OPA!**](${URL}) — Greek fare.`, `2. **[OPA!](${URL})**\n\n   Greek fare.`],
    ["a bare link", `1. [OPA!](${URL}) — Greek fare.`, `1. **[OPA!](${URL})**\n\n   Greek fare.`],
    ["a streaming name's mark", `1. **[OPA!](check "Avon")** - Greek fare.`, `1. **[OPA!](check "Avon")**\n\n   Greek fare.`],
    ["a paragraph, no list", `**[OPA!](${URL})** - Greek fare.`, `**[OPA!](${URL})**\n\nGreek fare.`],
    ["a target with brackets", "1. **[Foo](https://en.wikipedia.org/wiki/Foo_(bar))** - a page.",
      "1. **[Foo](https://en.wikipedia.org/wiki/Foo_(bar))**\n\n   a page."],
  ])("puts the name on its own line: %s", (_what, input, output) => {
    expect(nameLines(input)).toBe(output);
  });

  it.each([
    ["a bold name with no link", "1. **OPA!** - Greek fare."],
    ["a link inside a sentence", `Try [OPA!](${URL}) - it is good.`],
    ["a name with nothing after it", `1. **[OPA!](${URL})**`],
    ["a name with no separator", `1. **[OPA!](${URL})** has Greek fare.`],
    ["a mark that names nothing", "1. **[a taqueria](check)** - tacos."],
  ])("leaves %s as it is", (_what, input) => {
    expect(nameLines(input)).toBe(input);
  });

  it("splits a name's first mark only: the server links a name once", () => {
    const input = "1. **[OPA!](check)** - Greek fare.\n2. **[OPA!](check)** - again.";
    expect(nameLines(input)).toBe("1. **[OPA!](check)**\n\n   Greek fare.\n2. **[OPA!](check)** - again.");
  });

  // The streamed reply (its marks) and the saved one (the server's addresses) lay each name
  // out the same way, so nothing moves when the reply settles.
  it.each(NAME_LINK_MARKDOWN.map((c) => [c.id, c] as const))(
    "%s: streamed and saved split alike",
    (_id, c) => {
      const saved = c.markdown.replace(/\]\((?:[^()\n]|\([^()\n]*\))*\)/, `](${c.url})`);
      const lines = (text: string, streaming = false) => nameLines(text, { streaming }).split("\n").length;
      expect(lines(c.markdown, true)).toBe(lines(saved));
    },
  );

  // The API's `is_a_name` answers the same cases (test_reply_links.py).
  it.each(NAMES.map((c) => [c.words, c.name] as const))("%s names a thing: %s", (words, name) => {
    expect(isLinkableName(words)).toBe(name);
  });

  it("while streaming, splits an address the model wrote only when it is a search or Maps link", () => {
    const written = "1. **[OPA!](https://opa-site.com)** - Greek fare.";
    // The server keeps it only when the turn's results gave it; the saved reply's links are its own.
    expect(nameLines(written, { streaming: true })).toBe(written);
    expect(nameLines(written)).toBe("1. **[OPA!](https://opa-site.com)**\n\n   Greek fare.");
    expect(nameLines(`1. **[OPA!](${URL})** - Greek fare.`, { streaming: true }))
      .toBe(`1. **[OPA!](${URL})**\n\n   Greek fare.`);
  });

  it("leaves code alone", () => {
    const code = "```\n1. **[OPA!](x)** - y\n```";
    expect(nameLines(code)).toBe(code);
  });
  // Only a mark the server will link is drawn blue while streaming; the rest are their words
  // already, so nothing changes colour when the reply settles (review of #3043).
  it("leaves a streaming mark as a link only when the server will link it", () => {
    const written = [
      "Try [Zuni Café](check) or [a taqueria](check).",
      "## [Zuni Café](check)",
      "Back at [Zuni Café](check) again.",
    ].join("\n");
    expect(marksAsSaved(written)).toBe(
      ["Try [Zuni Café](check) or a taqueria.", "## Zuni Café", "Back at Zuni Café again."].join("\n"),
    );
  });

  it("leaves a heading's mark for the server, and the first mark after it, as the saved reply will", () => {
    const written = "## [Zuni Café](check)\nGo to [Zuni Café](check).";
    expect(marksAsSaved(written)).toBe("## Zuni Café\nGo to [Zuni Café](check).");
  });

  // The server reads no mark inside code (review 2 of #3043).
  it("leaves a mark inside code as written, and never counts it", () => {
    const written = "Write `[Zuni Café](check)` then visit [Zuni Café](check), not `[a taqueria](check)`.";
    expect(marksAsSaved(written)).toBe(written);
  });

  // A span of several backticks closes as `/(`+)[^\n]*?\1/` closes it (review of #3065): on
  // the first later run as long as the opener, on the longest later run when that is longer
  // than half the opener, or on the opener's own second half.
  it.each([
    ["a shorter closer longer than half", "```a`` [b](check) ``", "```a`` b ``"],
    ["the opener's own half, then a one-tick span", "``` [b](check) `", "``` [b](check) `"],
    ["the opener's own halves, nothing after", "```` [b](check)", "```` [b](check)"],
    ["a closer as long as the opener", "``x`y [b](check) ``", "``x`y [b](check) ``"],
    ["no closer at all", "`a [b](check)", "`a b"],
    ["a span, then a mark after it", "``a` [b](check) `` [c](check)", "``a` [b](check) `` c"],
    ["a name's second mark past a span", "Try `x` then [Zuni Café](check) and ``y`` [Zuni Café](check)",
      "Try `x` then [Zuni Café](check) and ``y`` Zuni Café"],
  ])("reads a code span's backticks: %s", (_what, written, saved) => {
    expect(marksAsSaved(written)).toBe(saved);
  });

  // The open line streams through the same rule (review 2 of #3043): a second mark and a kind
  // of thing are words before their line closes, never blue first.
  it("treats the open line's marks as the saved reply will", () => {
    const streamed = "Try [Zuni Café](check) first.\nBack at [Zuni Café](check) again, or try [a taqueria](check) near";
    const { prepared } = preprocessMarkdownForStream(streamed, null);
    expect(prepared).toContain("Back at Zuni Café again, or try a taqueria near");
    expect(prepared).toContain("[Zuni Café](check)");
  });
});
