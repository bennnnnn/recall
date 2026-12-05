import { preprocessMarkdown, splitInlineMath } from "@/lib/markdown/preprocess";
import { preprocessMarkdownForStream } from "@/lib/markdown/preprocessStream";
import { markdownItInstance } from "@/lib/markdown/parser";
import { restoreMathEscapes } from "@/lib/math/text";
import { layoutCalculations } from "@/lib/markdown/calculationLayout";
import { codeSpanMayStillClose, readInlineCodeSpan } from "@/lib/markdown/inlineCode";
import { repairInlineTokenBoundaries } from "@/lib/markdown/inlineBoundaries";
import { parseRichMathText } from "@/lib/markdown/richMathText";
import { prepareStreamingMathText } from "@/lib/math/streaming";

/**
 * What the reader sees once markdown-it and the renderer's `$...$` split
 * have run: code spans, maths spans and the flattened visible text.
 */
function seen(markdown: string) {
  const prepared = preprocessMarkdown(markdown);
  const code: string[] = [];
  const math: string[] = [];
  let text = "";
  for (const block of markdownItInstance.parse(prepared, {})) {
    for (const token of block.children ?? []) {
      if (token.type === "code_inline") {
        code.push(token.content);
        text += token.content;
      } else if (token.type === "text") {
        for (const part of splitInlineMath(token.content)) {
          if (part.type === "math") math.push(restoreMathEscapes(part.value));
          text += part.value;
        }
      } else if (token.type === "softbreak" || token.type === "hardbreak") {
        text += " ";
      }
    }
    if (block.type === "paragraph_close" || block.type === "heading_close") text += "\n";
  }
  return { prepared, code, math, text: text.trim() };
}

// Recall's reply to "Explain this code line by line, then show the value of
// total after each iteration" rendered as
// "n is $2 $. total += n means total$ $. total + = total + n. So, total` becomes$ 0 + 2 = 2$."
const ITERATION =
  "- **Iteration 1**: `n` is $2$. `total += n` means `total = total + n`. So, `total` becomes $0 + 2 = 2$.";

describe("inline code and inline maths in one line", () => {
  it("keeps the reported iteration line as code spans and two maths spans", () => {
    const view = seen(ITERATION);
    expect(view.code).toEqual(["n", "total += n", "total = total + n", "total"]);
    expect(view.math).toEqual(["2", "0 + 2 = 2"]);
    expect(view.text).not.toMatch(/[$`]/);
    expect(view.text).toBe(
      "Iteration 1: n is 2. total += n means total = total + n. So, total becomes 0 + 2 = 2.",
    );
  });

  it("streams the iteration line the same way it settles", () => {
    const source = `${ITERATION}\n`;
    expect(preprocessMarkdownForStream(source, null).prepared).toBe(preprocessMarkdown(source));
  });

  it.each([
    {
      name: "a dollar inside backticks",
      source: "`total` is `$5` and `x$` then $y = 2$.",
      code: ["total", "$5", "x$"],
      math: ["y = 2"],
      text: "total is $5 and x$ then y = 2.",
    },
    {
      name: "a dollar right after a backtick",
      source: "So `total`$ becomes 2.",
      code: ["total"],
      math: [],
    },
    {
      name: "a price on each side of a code span",
      source: "Costs $5 and `total` is $3.",
      code: ["total"],
      math: [],
      text: "Costs $5 and total is $3.",
    },
    {
      name: "backticks inside a dollar pair",
      source: "The value $`total`$ is 2.",
      code: ["total"],
      math: [],
      text: "The value total is 2.",
    },
    {
      name: "a code span opening a dollar pair",
      source: "If $`total` + 2$ is even, stop.",
      code: ["total"],
      math: [],
      text: "If total + 2 is even, stop.",
    },
    {
      name: "spaces inside the dollars",
      source: "`n` is $2 $, so `total` becomes $ 0 + 2 = 2$.",
      code: ["n", "total"],
      math: ["2", "0 + 2 = 2"],
      text: "n is 2, so total becomes 0 + 2 = 2.",
    },
    {
      name: "an odd number of dollars",
      source: "`n` is $2$, so `total` is $2 and `x` is $3$.",
      code: ["n", "total", "x"],
      math: ["2", "3"],
      text: "n is 2, so total is $2 and x is 3.",
    },
    {
      name: "prices around code",
      source: "Prices: $5 and $10, and `total` is $15.",
      code: ["total"],
      math: [],
      text: "Prices: $5 and $10, and total is $15.",
    },
  ])("renders $name without stray delimiters", ({ source, code, math, text }) => {
    const view = seen(source);
    expect(view.code).toEqual(code);
    expect(view.math).toEqual(math);
    expect(view.text).not.toContain("`");
    if (text) expect(view.text).toBe(text);
  });

  it("keeps a lone dollar after code as literal text", () => {
    const view = seen("So `total`$ becomes 2.");
    expect(view.text.replace(/\s+/g, " ")).toMatch(/^So total ?\$ becomes 2\.$/);
  });
});

describe("inline code at the end of a line", () => {
  it("keeps the closing backtick of a bold label's code", () => {
    const view = seen(
      "**Line 1:** `total = 0`\nCreates a variable `total` and sets it to `0`.",
    );
    expect(view.code).toEqual(["total = 0", "total", "0"]);
    expect(view.math).toEqual([]);
    expect(view.text).not.toContain("`");
  });

  it("keeps the closing backtick of a list item's code", () => {
    const view = seen("1. `IndexError` when you read `numbers[2]`\n2. **Final output:** `12`");
    expect(view.code).toEqual(["IndexError", "numbers[2]", "12"]);
    expect(view.text).not.toContain("`");
  });

  it("still drops an unpaired trailing backtick", () => {
    const view = seen("✅ Check sum: 2 + 8 + 32 = 42`");
    expect(view.text).not.toContain("`");
  });

  it("puts the explanation under a bold label's code on its own row", () => {
    const prepared = preprocessMarkdown(
      "**Line 1:** `total = 0`\nCreates a variable `total`.",
    );
    expect(prepared).toBe("**Line 1:** `total = 0`\n\nCreates a variable `total`.");
  });
});

describe("code spans are never typeset as maths", () => {
  it.each([
    "0",
    "12",
    "x = 5",
    "i += 1",
    "x = x + 1",
    "my_list",
    "n_items + 1",
    "range(n_items)",
    "len(my_list) - 1",
    String.raw`print("a\nb")`,
    "x ** 2",
    "total = total + n",
    "$5",
    "x$",
  ])("keeps `%s` as code", (snippet) => {
    const view = seen(`Use \`${snippet}\` here.`);
    expect(view.code).toEqual([snippet]);
    expect(view.math).toEqual([]);
  });

  it.each([
    ["`$x^2$`", "x^2"],
    ["`2 + 8 + 32 = 42`", "2 + 8 + 32 = 42"],
    ["`x^2 + 1`", "x^2 + 1"],
    ["`" + String.raw`\frac{1}{2}` + "`", String.raw`\frac{1}{2}`],
  ])("still reads %s as maths", (snippet, latex) => {
    const view = seen(`Check: ${snippet}`);
    expect(view.code).toEqual([]);
    expect(view.math).toEqual([latex]);
  });
});

// Every string pass reads a code span as markdown-it does (lib/markdown/inlineCode.ts): it
// closes on a run of its own length, so `a``b` is one span. Four passes had copies that
// closed on any longer run's first tick and read `a` and `b` as two.
describe("one code-span reader for every pass", () => {
  it("leaves `a``b` one span when repairing token boundaries", () => {
    expect(repairInlineTokenBoundaries("`a``b` $x_1$")).toBe("`a``b` $x_1$");
  });

  it("reads `a``b` as one code part in a rich body", () => {
    expect(parseRichMathText("`a``b` $x_1$")).toEqual([
      { type: "code", value: "a``b" },
      { type: "text", value: " " },
      { type: "math", value: "x_1" },
    ]);
  });

  it("protects the maths after a span a longer run does not close, in the live tail", () => {
    const { text, pending } = prepareStreamingMathText("`a```b` $x_1$");
    expect(pending).toBe(false);
    expect(text.startsWith("`a```b` $")).toBe(true);
    expect(text).not.toContain("x_1");
  });

  it.each([
    ["a later list item", "- Press the ` key\n- $x_1$"],
    ["a blank line", "Press the `\n\n$x_1$"],
    ["an escape", "Type \\` then $x_1$"],
  ])("draws the maths after a lone tick that %s keeps from closing, in the live tail", (_why, tail) => {
    const { text, pending } = prepareStreamingMathText(tail);
    expect(pending).toBe(false);
    expect(text).not.toContain("x_1");
  });

  it("holds the live tail as typed while a tick may still close", () => {
    expect(prepareStreamingMathText("Press the ` key then $x_1$").text).toContain("x_1");
  });

  it("never folds \\(...\\) inside a span, folds it after an escaped tick, and stops a span at a list item", () => {
    const code = "Type a``b, then `\\(x\\)` stays code.";
    expect(layoutCalculations(code)).toBe(code);
    expect(layoutCalculations("Type \\` then \\(x = 2 = 2\\) and `y`")).toBe("Type \\` then $x = 2 = 2$ and `y`");
    expect(layoutCalculations("- Press the ` key\n- \\(F = ma = 2 \\cdot 3 = 6\\)\n- Type `y` next")).toBe(
      "- Press the ` key\n- $F = ma$  \n  $F = 2 \\cdot 3$  \n  $F = 6$\n- Type `y` next",
    );
  });
});

describe("where a code span may close", () => {
  /** Every complete code span the reader finds, in order. */
  function spans(text: string): string[] {
    const found: string[] = [];
    for (let i = 0; i < text.length; i += 1) {
      const end = readInlineCodeSpan(text, i);
      if (end != null) {
        found.push(text.slice(i, end));
        i = end - 1;
      }
    }
    return found;
  }

  /** The code spans markdown-it draws, as their source would read them. */
  function markdownItSpans(text: string): number {
    let count = 0;
    for (const token of markdownItInstance.parse(text, {})) {
      for (const child of token.children ?? []) if (child.type === "code_inline") count += 1;
    }
    return count;
  }

  it.each([
    ["a plain next line", "Press `a\nb` now", ["`a\nb`"]],
    ["a later list item", "- Press the ` key\n- Type `y` next", ["`y`"]],
    ["a later numbered item", "1. Press the ` key\n2. Type `y` next", ["`y`"]],
    ["a heading below", "Press the ` key\n## Type `y` next", ["`y`"]],
    ["a heading's own line", "## Press the ` key\nType `y` next", ["`y`"]],
    ["a table row", "| ` | tick |\n| `y` | code |", ["`y`"]],
    ["a blank line", "Press the ` key\n\nType `y` next", ["`y`"]],
  ])("crosses %s as markdown-it does", (_where, text, expected) => {
    expect(spans(text)).toEqual(expected);
    expect(markdownItSpans(text)).toBe(expected.length);
  });

  it("may still close while its paragraph runs to the end of what has streamed", () => {
    expect(codeSpanMayStillClose("Press the ` key", 10)).toBe(true);
    expect(codeSpanMayStillClose("Press the ` key\n", 10)).toBe(true);
    expect(codeSpanMayStillClose("Press the ` key\n- next", 10)).toBe(false);
    expect(codeSpanMayStillClose("Press the ` key\n\nnext", 10)).toBe(false);
    expect(codeSpanMayStillClose("Press the \\` key", 11)).toBe(false);
    expect(codeSpanMayStillClose("Press `y` now", 6)).toBe(false);
  });
});
