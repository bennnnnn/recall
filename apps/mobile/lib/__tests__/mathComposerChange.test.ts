import { caretAfterMathBarClose } from "@/lib/math/keyboard/composerChange";
import { applyPinnedTextChange } from "@/lib/math/keyboard/pinnedChange";

describe("applyPinnedTextChange", () => {
  const frac = "$\\frac{8}{8}$";
  const pinFront = { start: 0, end: 0 };

  it("replays a denominator keystroke at the preview caret", () => {
    const native = "$\\frac{8}{8g}$";
    expect(applyPinnedTextChange(frac, native, pinFront)).toEqual({
      text: "g$\\frac{8}{8}$",
      caret: 1,
    });
  });

  it("keeps an insert that already landed on the pin", () => {
    expect(applyPinnedTextChange(frac, `do ${frac}`, pinFront)).toEqual({
      text: `do ${frac}`,
      caret: 3,
    });
  });

  it("backspaces in front of the formula, not inside a slot", () => {
    const prev = "a$\\frac{8}{8}$";
    const nativeDenDelete = "a$\\frac{8}{}$";
    expect(
      applyPinnedTextChange(prev, nativeDenDelete, { start: 1, end: 1 }),
    ).toEqual({
      text: "$\\frac{8}{8}$",
      caret: 0,
    });
  });

  it("inserts into the denominator when that slot is pinned", () => {
    const den = frac.indexOf("8}$") + 1;
    expect(applyPinnedTextChange(frac, "$\\frac{8}{8g}$", { start: den, end: den })).toEqual({
      text: "$\\frac{8}{8g}$",
      caret: den + 1,
    });
  });
});

// Owner's chat, 2026-12-26: `$\\frac{y}{}$` deleted on the phone's keyboard left `$\\frac`, and
// "y+y=2y" typed next was sent as `$\\frac y+y=2y`.
describe("the phone's Backspace in drawn maths", () => {
  /** Backspace pressed `times` times, each taking `width` characters, from the end or `caret`. */
  function press(text: string, times: number, { caret = text.length, width = 1 } = {}): string[] {
    const drafts: string[] = [];
    for (let i = 0; i < times && caret > 0; i += 1) {
      const from = Math.max(0, caret - width);
      const native = text.slice(0, from) + text.slice(caret);
      ({ text, caret } = applyPinnedTextChange(text, native, { start: caret, end: caret }));
      drafts.push(text);
    }
    return drafts;
  }

  it("deletes a half-filled fraction as the pad does, never its code", () => {
    expect(press("$\\frac{y}{}$", 2)).toEqual(["$\\frac{}{}$", ""]);
  });

  it.each([
    "$\\frac{y}{3}+y=2y$", "$\\sqrt{x+1}$", "$x^{2}+1$", "$\\pi r^{2}$", "$\\frac{\\sqrt{2}}{x^{3}}$",
    "solve $\\frac{1}{2}x=3$ for me", "$x^{2}$ and $\\frac{1}{2}$",
    "$$\\frac{1}{2}$$", "a $$x^{2}$$ b", "$x$$\\frac{1}{2}$", "$x$$x^{2}$$\\pi$", "$x\\$$", "$\\$$", "costs \\$5 or $\\frac{1}{2}$", "$\\lceil x\\rceil2y$",
    "(see $\\frac{1}{2}$)", "[$x^{2}$] ($\\sqrt{x}$)",
  ])("keeps %s whole maths at every press, down to nothing", (draft) => {
    for (const width of [1, 3]) {
      const drafts = press(draft, 60, { width });
      expect(drafts.at(-1)).toBe("");
      for (const left of drafts) {
        expect((left.match(/(?<!\\)\$/g) ?? []).length % 2).toBe(0);
        expect(left.split("{").length).toBe(left.split("}").length);
        expect(left).not.toMatch(/\\(?:frac|sqrt)(?!\{)/);
      }
    }
  });

  // Review of #3258: drafts it got wrong, one of them without end; and a key whose code ends in two braces.
  it.each([
    ["$\\lceil x\\rceil2y$", "$\\lceil x\\rceil2".length, "$\\lceil x\\rceil y$"],
    ["$$\\frac{1}{2}$$", undefined, "$$\\frac{1}{}$$"],
    ["$x\\$$", undefined, "$x$"],
    ["\\$$x$", 2, "$x$"],
    ["$x$ costs 5$", undefined, "$x$ costs 5"],
    ["(see $\\frac{1}{2}$)", "(see $\\frac{1}{2}$".length, "(see $\\frac{1}{}$)"],
    ["$\\frac{d}{d{}}$", "$\\frac{d}{d{}".length, "$\\frac{d}{d}$"],
  ])("takes one symbol from %s", (draft, caret, left) => {
    expect(press(draft, 1, { caret })).toEqual([left]);
  });

  // Late review of #3258: the price was read as the formula's start, and its code was eaten.
  it.each(["I paid $5 for ", "solve $$ now ", "$5 or $6, then ", "$5 ", "I paid $5"])("keeps the maths whole after %s", (words) => {
    expect(press(`${words}$\\frac{1}{2}$`, 4)).toEqual([
      `${words}$\\frac{1}{}$`, `${words}$\\frac{}{}$`, words, words.slice(0, -1),
    ]);
  });

  it.each(["I paid $5", "solve $$ now "])("never leaves half a brace after %s, two formulas touching", (words) => {
    for (const left of press(`${words}$P(\\operatorname{sum}(x^{2}))$$x$`, 40, { width: 3 })) {
      expect(left.split("{").length).toBe(left.split("}").length);
    }
  });

  // Review of #3261: a digit typed straight after the formula hid it.
  it.each(["5", "10 apples"])("keeps the maths whole before %s", (words) => {
    const caret = "$\\frac{1}{2}$".length;
    expect(press(`$\\frac{1}{2}$${words}`, 3, { caret })).toEqual([`$\\frac{1}{}$${words}`, `$\\frac{}{}$${words}`, words]);
  });

  // Second review of #3261: what is a price, and what only looks like one.
  it.each([
    ["$5 kg$ and $x$", undefined, "$5 kg$ and "],
    ["$2 $ and $x$", undefined, "$2 $ and "],
    ["$5$ costs $10", 3, " costs $10"],
    ["$x$ and \\(\\frac{1}{2}\\)", undefined, "$x$ and \\(\\frac{1}{}\\)"],
    ["\\(x\\)", undefined, ""],
    // Third review: a number, one mark, a formula; an opener with no end; `\[…\]`, which the composer shows as text.
    ["$1$+$\\frac{1}{2}$", undefined, "$1$+$\\frac{1}{}$"],
    ["$2$,$x$", undefined, "$2$,"],
    ["$1$5", 3, "5"],
    ["$1$+\\pi $\\frac{1}{2}$", undefined, "$1$+\\pi $\\frac{1}{}$"],
    ["I paid $5 for $$\\frac{1}{2}$$", undefined, "I paid $5 for $$\\frac{1}{}$$"],
    ["$x$ \\[a \\\\] $\\frac{1}{2}$", undefined, "$x$ \\[a \\\\] $\\frac{1}{}$"],
    ["$1$\\times $\\frac{1}{2}$", undefined, "$1$\\times $\\frac{1}{}$"],
    ["$2$x^2+$\\frac{1}{2}$", undefined, "$2$x^2+$\\frac{1}{}$"],
    ["$2$\\pi$\\frac{1}{2}$", undefined, "$2$\\pi$\\frac{1}{}$"],
    ["I paid $.50 for$\\frac{1}{2}$", undefined, "I paid $.50 for$\\frac{1}{}$"],
    ["$x^{2}$$2$$\\sqrt{3}$", undefined, "$x^{2}$$2$$\\sqrt{}$"],
    ["$x^{2}$ I paid $5 and $", undefined, "$x^{2}$ I paid $5 and "],
    ["I paid $ 5 for $\\frac{1}{2}$", undefined, "I paid $ 5 for $\\frac{1}{}$"],
    ["costs 5$ and $\\frac{1}{2}$", undefined, "costs 5$ and $\\frac{1}{}$"],
    ["5$\\frac{1}{2}$", undefined, "5$\\frac{1}{}$"],
    ["between $5-$10", undefined, "between $5-$1"],
    ["$2$x+$\\frac{1}{2}$", undefined, "$2$x+$\\frac{1}{}$"],
    ["$5$cm$\\frac{1}{2}$", undefined, "$5$cm$\\frac{1}{}$"],
    ["$y$ \\(a $\\frac{1}{2}$", undefined, "$y$ \\(a $\\frac{1}{}$"],
    ["$x$ and \\[\\frac{1}{2}\\]", undefined, "$x$ and \\[\\frac{1}{2}\\"],
    ["\\[x\\]", undefined, "\\[x\\"],
    ["I paid $5 for$\\frac{1}{2}$", undefined, "I paid $5 for$\\frac{1}{}$"],
    ["$2 x^{2} $m", "$2 x^{2} $".length, "$2 x^{2}$m"],
    ["$x$ see C:\\Users", undefined, "$x$ see C:\\User"],
    ["$x$ a|b|", undefined, "$x$ a|b"],
  ])("reads the marks of %s", (draft, caret, left) => {
    expect(press(draft, 1, { caret })).toEqual([left]);
  });

  it("answers a press at once in a draft of thousands of formulas", () => {
    const draft = "$x$ ".repeat(5000);
    const started = performance.now();
    press(draft, 5);
    expect(performance.now() - started).toBeLessThan(1000);
  });

  it("takes letters one at a time in the words beside the maths", () => {
    expect(press("solve $x$ now", 2)).toEqual(["solve $x$ no", "solve $x$ n"]);
    expect(press("a $x$", 3)).toEqual(["a ", "a", ""]);
  });
});

describe("caretAfterMathBarClose", () => {
  it("sits after the last formula, not at the start of the draft", () => {
    expect(caretAfterMathBarClose("solve $x^2+1$")).toBe("solve $x^2+1$".length);
    expect(caretAfterMathBarClose("hello")).toBe(5);
    expect(caretAfterMathBarClose("$x$ more")).toBe("$x$".length);
  });
});
