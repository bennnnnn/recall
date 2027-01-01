// Owner, 2026-12-28: a key that needs an input shows where it goes, as a fraction's empty
// boxes do. Every Trig and Calc key, the held ones too, drawn as the calculator draws them.
import { render } from "@testing-library/react-native";

import { MathDraftPreview } from "@/features/chat/components/MathDraftPreview";
import { spliceMathBackspace } from "@/lib/math/keyboard/draftSlots";
import { heldKeys } from "@/lib/math/keyboard/holds";
import { mathKeySpec, padRows } from "@/lib/math/keyboard/pages";
import { autoAdvanceNextEmptySlot, caretStepLeft, caretStepRight, spliceMathInsert, tapAdvancesToNextSlot } from "@/lib/math/keyboard/symbols";
import { isUnfinished } from "@/lib/math/live/serverDraft";

type Draft = { text: string; caret: number };

function press({ text, caret }: Draft, id: string): Draft {
  if (id === "→") return { text, caret: caretStepRight(text, caret) };
  if (id === "←") return { text, caret: caretStepLeft(text, caret) };
  if (id === "⌫") {
    const cut = spliceMathBackspace(text, { start: caret, end: caret });
    return { text: cut.text, caret: cut.selection.start };
  }
  const spec = mathKeySpec(id);
  const jump = tapAdvancesToNextSlot(text, caret, id);
  if (jump != null) return { text, caret: jump };
  const typed = spliceMathInsert(text, { start: caret, end: caret }, spec);
  const next = autoAdvanceNextEmptySlot(text, caret, typed.text, typed.selection.start, spec);
  return { text: typed.text, caret: next ?? typed.selection.start };
}

const typed = (keys: string[]): Draft => keys.reduce(press, { text: "", caret: 0 });

/** The empty boxes drawn for a draft, those with the caret among them, and the carets drawn in all. */
async function drawn({ text, caret }: Draft, sent = false) {
  const view = await render(<MathDraftPreview input={text} caret={caret} sent={sent} showCaret={!sent} />);
  const count = (id: RegExp) => view.queryAllByTestId(id, { includeHiddenElements: true }).length;
  const waiting = count(/^math-slot-.*-placeholder$/);
  const here = count(/^math-slot-(?:num|den|sqrt|nroot-index|sub|sup|brace|abs|group|vec|hint|row-\d)-caret$/);
  const carets = count(/-caret(?:-start|-end|-inside|-between)?$/);
  await view.unmount();
  return { boxes: waiting + here, here, carets };
}

/** Each key's empty boxes; a key not named here is a whole symbol or number and has none. */
const BOXES: Record<string, number> = {
  sin: 1, cos: 1, tan: 1, cot: 1, sec: 1, csc: 1, arcsin: 1, arccos: 1, arctan: 1,
  sinh: 1, cosh: 1, tanh: 1, coth: 1, sech: 1, csch: 1, arccot: 1, arcsec: 1, arccsc: 1,
  arcsinh: 1, arccosh: 1, arctanh: 1,
  deg: 1, prime: 1, sqrt: 1, cbrt: 1, nroot: 2, sup: 1, sub: 1, frac: 2, parens: 1, abs: 1, brackets: 1, braces: 1,
  int: 1, iint: 1, iiint: 1, oint: 1, dint: 3, sum: 3, prod: 3, lim: 3, "lim-right": 2, "lim-left": 2,
  der: 1, der2: 1, ddt: 1, ddv: 2, "partial-x": 1, "partial-y": 1, vec: 1,
  euler: 1, tenpow: 1, ln: 1, log: 1, logn: 2,
};

const KEYS = (["trig", "calc"] as const).flatMap((page) =>
  padRows(page).flat().flatMap((cell) =>
    cell.kind === "insert" ? [cell.spec.id, ...heldKeys(page, cell.spec.id).map((spec) => spec.id)] : [],
  ),
);

describe("every Trig and Calc key", () => {
  it.each([...new Set(KEYS)])("%s shows where its inputs go, the caret in the first", async (id) => {
    const boxes = BOXES[id] ?? 0;
    expect(await drawn(typed([id]))).toEqual({ boxes, here: boxes ? 1 : 0, carets: 1 });
    // After a sum, inside a fraction and inside a root it is the same, beside the denominator's box.
    expect(await drawn(typed(["digit-2", "plus", id]))).toEqual({ boxes, here: boxes ? 1 : 0, carets: 1 });
    if (boxes) {
      expect(await drawn(typed(["frac", id]))).toEqual({ boxes: boxes + 1, here: 1, carets: 1 });
      // The caret waits in the numerator, where the input goes, not in the denominator.
      for (const outer of ["frac", "nroot", "logn"]) {
        const { text, caret } = typed([outer, id]);
        expect(text.slice(caret)).toMatch(/(?:\{\}|\(\))\$$/);
      }
      expect(await drawn(typed(["sqrt", id]))).toEqual({ boxes, here: 1, carets: 1 });
      expect(isUnfinished(typed([id]).text)).toBe(true);
    }
  });
});

describe("the boxes in turn", () => {
  it.each<[string, string[], string, number[]]>([
    ["a limit", ["lim", "var-x", "→", "digit-0", "→", "var-x"], "$\\lim_{x\\to 0}x$", [3, 2, 2, 1, 1, 0]],
    ["a limit, by the arrow key", ["lim", "var-x", "to", "digit-0", "→", "var-x"], "$\\lim_{x\\to 0}x$", [3, 2, 2, 1, 1, 0]],
    ["bounds", ["dint", "digit-0", "→", "digit-1", "→", "var-x", "dx"], "$\\int_{0}^{1}x\\,dx$", [3, 2, 2, 1, 1, 0, 0]],
    ["a sum", ["sum", "var-n", "eq", "digit-1", "→", "digit-3", "→", "var-n"], "$\\sum_{n=1}^{3}n$", [3, 2, 2, 2, 2, 1, 1, 0]],
    ["a derivative", ["der", "var-x", "sq"], "$\\frac{d}{dx}x^{2}$", [1, 0, 0]],
    ["any variable", ["ddv", "var-t", "→", "→", "var-t"], "$\\frac{d}{d{t}}t$", [2, 1, 1, 1, 0]],
    ["an angle", ["deg", "digit-3", "digit-0"], "$30^{\\circ}$", [1, 0, 0]],
    ["a prime", ["prime", "var-t"], "$t^{\\prime}$", [1, 0]],
  ])("%s", async (_, keys, source, boxes) => {
    let draft: Draft = { text: "", caret: 0 };
    const shown: number[] = [];
    for (const key of keys) {
      draft = press(draft, key);
      const now = await drawn(draft);
      expect(now.carets).toBe(1);
      shown.push(now.boxes);
    }
    expect(draft.text).toBe(source);
    expect(shown).toEqual(boxes);
  });

  it("a bound with a fraction in it still leaves the box after the sign", async () => {
    const draft = typed(["dint", "digit-0", "→", "sqrt", "frac", "digit-1", "frac", "digit-2", "→", "→", "→"]);
    expect(draft.text).toBe("$\\int_{0}^{\\sqrt{\\frac{1}{2}}}$");
    expect(await drawn(draft)).toEqual({ boxes: 1, here: 1, carets: 1 });
    expect(isUnfinished(draft.text)).toBe(true);
    const inside = typed(["frac", "dint", "digit-0", "→", "sqrt", "frac", "digit-1", "frac", "digit-2", "→", "→", "→", "frac"]);
    expect(inside.text).toBe("$\\frac{\\int_{0}^{\\sqrt{\\frac{1}{2}}}\\frac{}{}}{}$");
  });

  it("a sign in a numerator takes the next key, then → goes on to the denominator", () => {
    expect(typed(["frac", "int", "var-x", "→", "digit-2"]).text).toBe("$\\frac{\\int x}{2}$");
    expect(typed(["frac", "der", "var-x", "→", "digit-2"]).text).toBe("$\\frac{\\frac{d}{dx}x}{2}$");
    expect(typed(["frac", "int", "frac", "var-x", "→", "digit-2"]).text).toBe("$\\frac{\\int \\frac{x}{2}}{}$");
    expect(typed(["frac", "lim", "var-x", "→", "digit-0", "→", "frac"]).text).toBe("$\\frac{\\lim_{x\\to 0}\\frac{}{}}{}$");
    expect(typed(["frac", "dint", "digit-0", "→", "digit-1", "→", "frac"]).text).toBe("$\\frac{\\int_{0}^{1}\\frac{}{}}{}$");
    // Left empty, the draft is not finished, whatever stands under it.
    expect(isUnfinished(typed(["frac", "int", "→", "digit-2"]).text)).toBe(true);
    expect(isUnfinished(typed(["frac", "int", "var-x", "→", "digit-2"]).text)).toBe(false);
    // A whole value still goes straight on.
    expect(typed(["frac", "pi", "digit-2"]).text).toBe("$\\frac{\\pi }{2}$");
  });

  it("the lim key goes with one delete, and a typed limit a piece at a time", () => {
    expect(typed(["digit-2", "plus", "lim", "⌫"])).toEqual(typed(["digit-2", "plus"]));
    expect(typed(["lim", "→", "→", "⌫"]).text).toBe("");
    expect(typed(["lim", "←", "⌫"]).text).toBe("");
    expect(typed(["frac", "lim", "←", "⌫"])).toEqual(typed(["frac"]));
    expect(typed(["digit-2", "lim", "←", "⌫"]).text).toBe("$\\lim_{\\to }$");
    // From the denominator beside it too.
    const beside = { text: "$\\frac{\\lim_{\\to }}{}$", caret: "$\\frac{\\lim_{\\to }}{".length };
    expect(press(beside, "⌫")).toEqual(typed(["frac"]));
    const filled = { text: "$\\frac{\\lim_{x\\to }}{}$", caret: "$\\frac{\\lim_{x\\to }}{".length };
    expect(press(filled, "⌫").text).toBe("$\\frac{\\lim_{\\to }}{}$");
    expect(typed(["lim", "var-x", "→", "digit-0", "⌫"]).text).toBe("$\\lim_{x\\to }$");
  });

  it("a delete too many steps over lim's own arrow, never takes it", () => {
    const limit = ["lim", "var-x", "→", "digit-1", "digit-0"];
    expect(typed([...limit, "⌫", "⌫"]).text).toBe("$\\lim_{x\\to }$");
    expect(typed([...limit, "⌫", "⌫", "⌫", "var-t", "→", "digit-2"]).text).toBe("$\\lim_{t\\to 2}$");
    expect(typed([...limit, "⌫", "⌫", "⌫", "⌫"]).text).toBe("");
    expect(typed([...limit, "←", "←", "⌫"]).text).toBe("$\\lim_{\\to 10}$");
    // Past the whole limit it is the same, and an empty first side keeps the number after it.
    expect(typed([...limit, "⌫", "⌫", "→", "⌫"]).text).toBe("$\\lim_{\\to }$");
    expect(typed(["lim", "→", "digit-0", "←", "←", "⌫"]).text).toBe("$\\lim_{\\to 0}$");
  });

  it("a limit has one arrow however often → is tapped, and a stray one can be deleted", () => {
    for (const again of [["to", "to"], ["→", "to"], ["←", "to"], ["to", "digit-0", "to"]]) {
      expect(typed(["lim", "var-x", ...again]).text.match(/\\to/g)).toHaveLength(1);
    }
    const end = "$\\lim_{x\\to \\to ".length;
    expect(press({ text: "$\\lim_{x\\to \\to }$", caret: end }, "⌫").text).toBe("$\\lim_{x\\to }$");
  });

  it("no arrow is lost outside a limit", () => {
    expect(typed(["var-x", "to", "digit-0"]).text).toBe("$x\\to 0$");
  });

  it("a sent message shows no empty box after a sign", async () => {
    expect((await drawn({ text: "$\\int $", caret: 0 }, true)).boxes).toBe(0);
  });
});

test("a displayed argument separator advances the caret without duplicating the comma", () => {
  expect(typed(["binom", "digit-5", "comma", "digit-2"]).text).toBe("$\\binom{5}{2}$");
  expect(typed(["binom", "binom", "digit-6", "comma", "digit-3"]).text).toBe("$\\binom{\\binom{6}{3}}{}$");
});

test("commas inside values, lists and occupied pairs stay editable", () => {
  for (const draft of ["\\binom{5|0}{}", "\\binom{mean(2|)}{}", "mean(2|)", "\\binom{5|}{2}", "\\binom{5+|}{}"]) {
    expect(tapAdvancesToNextSlot(draft.replace("|", ""), draft.indexOf("|"), "comma")).toBeNull();
  }
});
