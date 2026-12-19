/**
 * Each pass a streaming reply runs through reads a long run once (2026-12-14).
 *
 * A pattern tried from every position (`/[ \t]+$/`, `/(\d+)\s*$/`, `/^\s*X/m`, `/\[([^\]]+)\]…/`)
 * scanned a long run of spaces, digits, blank lines or `[` again from each of its characters:
 * quadratic, 60-400 ms at 16,000 characters on a Mac and several times that on a phone, on
 * every streamed chunk. Each input below took the old pattern at least five times the limit
 * (its time in jest on a Mac in each title); read once, it takes a few milliseconds.
 */

import { placeEmoji } from "@/features/chat/model/emojiPlacement";
import { guessLang, highlightPlainChunk } from "@/lib/codeTokenize";
import { looksLikeCode } from "@/lib/copyBlock";
import { spokenWithoutEmoji } from "@/lib/emoji";
import { mapClosedFences } from "@/lib/fence/scan";
import { parseQuizFence } from "@/lib/lesson/lessonFences";
import { markdownToCopyText } from "@/lib/markdown/plain";
import { preprocessMarkdown } from "@/lib/markdown/preprocess";
import { marksAsSaved } from "@/lib/markdown/nameLines";
import { layoutCheckVerificationLines } from "@/lib/markdown/preprocessMathChecks";
import { separateStandaloneBoldLines } from "@/lib/markdown/preprocessNormalize";
import { repairBrokenMarkdownLinks } from "@/lib/markdown/replyLinks";
import { withTypedLineBreaks } from "@/lib/markdown/typedLineBreaks";
import { bracketRuns } from "@/lib/math/gluedBrackets";
import { latexLeanEm } from "@/lib/math/glyphs";
import { repairLeakedMath } from "@/lib/math/healMathSource";
import { spliceMathInsert } from "@/lib/math/keyboard/catalog";
import { restoreCopiedFractions } from "@/lib/math/keyboard/pasteNormalize";
import { preprocessLatex } from "@/lib/math/latexPreprocess";
import { rewriteLatexStructure } from "@/lib/math/latexStructure";
import { typedScriptsAsMath } from "@/lib/math/typedScripts";
import { mermaidDisplaySource } from "@/lib/mermaid/displayLabels";

// The old patterns took 270 ms and up on these runs; a shared CI machine took 57 ms on a linear
// read (#3067), so the bound sits well between the two.
const LIMIT_MS = 120;

/** The fastest of three reads, so a first read's compile and a busy machine's pause are not counted. */
function expectFast(read: () => unknown): void {
  let fastest = Infinity;
  for (let run = 0; run < 3; run += 1) {
    const start = performance.now();
    read();
    fastest = Math.min(fastest, performance.now() - start);
  }
  expect(fastest).toBeLessThan(LIMIT_MS);
}

describe("a long run is read once", () => {
  it("closed fences: openers that never close, each searched to the end (old 1,000 ms)", () => {
    const text = Array.from({ length: 20_000 }, (_, i) => (i % 2 ? "```js" : "prose")).join("\n");
    expectFast(() => mapClosedFences(text, (_info, _body, original) => original));
  });

  it("emoji placement: spaces before a closing marker (old 650 ms)", () => {
    expectFast(() => placeEmoji(`🧠 **x**${"\t".repeat(20_000)}a`, "off", false));
  });

  it("a glued bracket's head: a run of digits before it (old 530 ms)", () => {
    expectFast(() => bracketRuns(`${"1".repeat(20_000)}\u0000(x^2+1)`, () => true));
  });

  it("the maths keyboard: the number before the caret, a pasted fraction (old 340 and 430 ms)", () => {
    const text = `${"1".repeat(16_000)}\u0000`;
    expectFast(() =>
      spliceMathInsert(text, { start: text.length, end: text.length }, {
        id: "convert",
        label: "convert",
        insert: "convert  to ",
        cursorOffset: 8,
        group: "pad",
        plain: true,
      }),
    );
    expectFast(() => restoreCopiedFractions(`${"1".repeat(16_000)}a`));
  });

  it("LaTeX structure: a dimension's digits, a matrix's spaces (old 350 and 520 ms)", () => {
    expectFast(() => rewriteLatexStructure(`\\hspace ${"1".repeat(16_000)}\n`));
    expectFast(() => rewriteLatexStructure(`\\matrix{a${" ".repeat(32_000)}!}`));
  });

  it("LaTeX preprocess: spaces before a line break or alignment mark (old 510 ms)", () => {
    expectFast(() => preprocessLatex(`x${"\t".repeat(16_000)}!`));
  });

  it("a formula's lean: the letters it ends on (old 310 ms)", () => {
    expectFast(() => latexLeanEm(`${"a".repeat(16_000)}\u0000`));
  });

  it("code: the highlighter's rules and the language guess (old 330-550 ms)", () => {
    expectFast(() => highlightPlainChunk(`${"1 ".repeat(8_000)}${"\n".repeat(16_000)}#include <x>`, "c"));
    // A streamed code block is guessed again on every chunk.
    expectFast(() => {
      for (let chunk = 0; chunk < 10; chunk += 1) guessLang(`${"\n".repeat(1_500)} `);
    });
    expectFast(() => {
      for (let chunk = 0; chunk < 30; chunk += 1) looksLikeCode(`${"\n".repeat(2_000)}a`);
    });
  });

  it("links: a run of `[` with no link after it (old 270-670 ms)", () => {
    expectFast(() => repairBrokenMarkdownLinks(`${"[".repeat(24_000)}!`));
    expectFast(() => markdownToCopyText(`${"\n".repeat(16_000)}1${"[".repeat(16_000)}!`));
    expectFast(() => preprocessMarkdown(`See ${"[".repeat(24_000)} x`));
  });

  // A line's backtick runs are read once (review of #3065): read again from every code span,
  // the first rewrite took 280 ms on the first line, and the old pattern 30 s on the long runs.
  it("a name's marks past code spans: many spans on a line, long runs of backticks", () => {
    expectFast(() => marksAsSaved(`${"Use `fooBar` and ".repeat(4_000)}[A](check)`));
    expectFast(() => marksAsSaved(`${"`".repeat(4_000)}a${"`".repeat(1_999)} [A](check)`));
  });

  it("a diagram's labels: a run of opening brackets (old 680 ms)", () => {
    expectFast(() => mermaidDisplaySource(`${"|".repeat(16_000)}\n${"(".repeat(16_000)} `));
  });

  it("line breaks and bold lines: a long run of blank lines or tabs (old 530-590 ms)", () => {
    expectFast(() => separateStandaloneBoldLines(`Intro\n${"\n".repeat(24_000)}a`));
    expectFast(() => withTypedLineBreaks(`${"\t".repeat(32_000)}\n`));
  });

  it("a run at a string's end, read back from the end (old 680-820 ms)", () => {
    const tabs = "\t".repeat(40_000);
    expectFast(() => parseQuizFence(JSON.stringify({ question: "q", options: ["a", "b"], answer: 0, code: `x${tabs}!` })));
    expectFast(() => spokenWithoutEmoji(`a${tabs}b 🧠`));
    expectFast(() => repairLeakedMath(`\\x${" ".repeat(40_000)}a`));
    expectFast(() => layoutCheckVerificationLines(`For x = 3${tabs}!\n`));
    expectFast(() => typedScriptsAsMath(`x^2${")".repeat(40_000)}a`));
  });
});
