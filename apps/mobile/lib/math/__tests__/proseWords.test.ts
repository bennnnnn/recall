import { hasTwoWordsInARow, proseWordCount } from "@/lib/math/proseWords";

/**
 * Each caller's former inline copy, kept verbatim as the oracle: routing a caller through
 * proseWordCount must give the same answer for every input.
 */
const WORD_GROUP_RE = /\\(?:text|textrm|textbf|textit|mathrm|mathbf|mathit|mbox|operatorname)\s*\{[^{}]*\}/g;
const COMMAND_RE = /\\[A-Za-z]+(?:\{[A-Za-z*]*\})?/g;
const MATH_WORD = /^[a-z]$|^(?:sin|cos|tan|sec|csc|cot|log|ln|exp|lim|max|min)$/i;

const OLD = {
  displayDollars: (text: string) =>
    (text.replace(WORD_GROUP_RE, " ").replace(COMMAND_RE, " ").match(/[A-Za-z]{3,}/g) ?? []).length,
  inlineMathWords: (text: string) =>
    (text.match(/[A-Za-z]{3,}/g) ?? []).filter((w) => !MATH_WORD.test(w)).length,
  inlineMathSpan: (text: string) =>
    (text.replace(/[_^]\{[^{}]*\}/g, " ").match(/[A-Za-z]{3,}/g) ?? []).length >= 2,
  normalizeImplicit: (text: string) =>
    (text.replace(/\\[a-zA-Z]+/g, " ").match(/[A-Za-z]{3,}/g) ?? []).length >= 2,
  answerLayout: (values: string[]) =>
    values.flatMap((value) => value.match(/[A-Za-z]{3,}/g) ?? []).length >= 2,
  pasteNormalize: (text: string) => (text.match(/[A-Za-z]{3,}/g)?.length ?? 0) >= 8,
  copyBlock: (text: string) => /\b[a-zA-Z]{3,}\b\s+\b[a-zA-Z]{3,}\b/.test(text),
};

const NEW = {
  displayDollars: (text: string) => proseWordCount(text, { drop: [WORD_GROUP_RE, COMMAND_RE] }),
  inlineMathWords: (text: string) => proseWordCount(text, { mathWords: MATH_WORD }),
  inlineMathSpan: (text: string) => proseWordCount(text, { drop: [/[_^]\{[^{}]*\}/g] }) >= 2,
  normalizeImplicit: (text: string) => proseWordCount(text, { drop: [/\\[a-zA-Z]+/g] }) >= 2,
  answerLayout: (values: string[]) =>
    values.reduce((words, value) => words + proseWordCount(value), 0) >= 2,
  pasteNormalize: (text: string) => proseWordCount(text) >= 8,
  copyBlock: (text: string) => hasTwoWordsInARow(text),
};

const PIECES = [
  "a", "x", "the", "answer", "sin", "Max", "log", "frac", "text", " ", "  ", "\n", "_", "^",
  "{", "}", "\\", "\\frac", "\\text{", "\\neq", "\\operatorname {", "W_{out}", "^{lost}", "2",
  "=", "+", "é", "ab", "abc1", "_x", "*", "per second", "\\begin{aligned}", "meters",
];

/** Deterministic strings built from pieces the callers' patterns care about. */
function corpus(count: number): string[] {
  let seed = 7;
  const next = () => {
    seed = (seed * 1103515245 + 12345) % 2147483648;
    return seed;
  };
  const out: string[] = [];
  for (let i = 0; i < count; i += 1) {
    const length = next() % 12;
    let text = "";
    for (let j = 0; j < length; j += 1) text += PIECES[next() % PIECES.length];
    out.push(text);
  }
  return out;
}

const SAMPLES = [
  "",
  "a night, and suites",
  "v = 20 \\text{ meters per second}",
  "(since m \\neq 0)",
  "(excluded values)",
  "W_{lost} + W_{out}",
  "sin x + cos y and then",
  "the answer",
  "2c^2",
  "A train leaves the station at noon travelling sixty miles per hour east",
  ...corpus(4000),
];

describe("proseWordCount", () => {
  it("counts runs of three or more Latin letters", () => {
    expect(proseWordCount("a night, and suites")).toBe(3);
    expect(proseWordCount("x = 2 + y")).toBe(0);
    expect(proseWordCount("café")).toBe(1);
  });

  it("cuts out what `drop` names first, in order, each as a space", () => {
    expect(proseWordCount("v = 20 \\text{ meters per second}", { drop: [WORD_GROUP_RE, COMMAND_RE] })).toBe(0);
    expect(proseWordCount("(since m \\neq 0)", { drop: [/\\[a-zA-Z]+/g] })).toBe(1);
    expect(proseWordCount("W_{lost}+W_{out}", { drop: [/[_^]\{[^{}]*\}/g] })).toBe(0);
    expect(proseWordCount("ab\\frac cd", { drop: [/\\[a-zA-Z]+/g] })).toBe(0);
  });

  it("leaves out maths words", () => {
    expect(proseWordCount("sin x then max", { mathWords: MATH_WORD })).toBe(1);
  });

  it.each(Object.keys(OLD) as (keyof typeof OLD)[])("%s answers as its former copy did", (site) => {
    for (const text of SAMPLES) {
      if (site === "answerLayout") {
        const values = text.split("$");
        expect(NEW.answerLayout(values)).toBe(OLD.answerLayout(values));
      } else {
        const oldRead = OLD[site] as (text: string) => number | boolean;
        const newRead = NEW[site] as (text: string) => number | boolean;
        expect([text, newRead(text)]).toEqual([text, oldRead(text)]);
      }
    }
  });
});

describe("hasTwoWordsInARow", () => {
  it("wants two whole words of three letters or more, next to each other", () => {
    expect(hasTwoWordsInARow("the answer")).toBe(true);
    expect(hasTwoWordsInARow("the x answer")).toBe(false);
    expect(hasTwoWordsInARow("abc1 def")).toBe(false);
  });
});
