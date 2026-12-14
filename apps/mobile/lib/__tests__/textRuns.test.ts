/**
 * `textRuns` gives what the end-anchored patterns it replaced gave (review of #3065): each
 * helper against its pattern on every short string of the characters the pattern reads.
 */

import { isSpaceChar, trailingNumberStart, trailingRunStart, trimTrailing } from "@/lib/textRuns";

/** Every string of up to `length` characters from `alphabet`. */
function allStrings(alphabet: readonly string[], length: number): string[] {
  let level = [""];
  const all = [""];
  for (let size = 1; size <= length; size += 1) {
    level = level.flatMap((text) => alphabet.map((ch) => text + ch));
    all.push(...level);
  }
  return all;
}

describe("textRuns", () => {
  it("reads `\\s` as `trimEnd` and the patterns do, for every UTF-16 unit", () => {
    const differ: number[] = [];
    for (let code = 0; code <= 0xffff; code += 1) {
      const ch = String.fromCharCode(code);
      if (isSpaceChar(ch) !== /\s/.test(ch) || isSpaceChar(ch) !== (ch.trimEnd() === "")) differ.push(code);
    }
    expect(differ).toEqual([]);
  });

  it("trims a run at the end as `replace(/[…]+$/, \"\")` did", () => {
    const inputs = allStrings([" ", "\t", "\n", ".", "a", " "], 6);
    const dotOrSpace = (ch: string) => ch === "." || isSpaceChar(ch);
    const differ = inputs.filter(
      (text) =>
        trimTrailing(text, dotOrSpace) !== text.replace(/[.\s]+$/, "") ||
        trimTrailing(text, (ch) => ch === " " || ch === "\t") !== text.replace(/[ \t]+$/, "") ||
        trailingRunStart(text, (ch) => ch === "\n") !== /\n*$/.exec(text)!.index,
    );
    expect(differ).toEqual([]);
  });

  it.each([
    ["1.2.3", 2],
    [".5", 1],
    ["12.", null],
    ["a12", 1],
    ["1.5", 0],
    ["x 3.25", 2],
    ["", null],
  ])("finds the number %j ends on from its first digit", (text, start) => {
    expect(trailingNumberStart(text)).toBe(start);
  });

  it("finds a number's start as `/\\d+(?:\\.\\d+)?$/` did, and after spaces as `/(\\d+(?:\\.\\d+)?)\\s*$/`", () => {
    const inputs = allStrings(["1", "2", ".", "a", " "], 6);
    const differ = inputs.filter((text) => {
      const plain = /\d+(?:\.\d+)?$/.exec(text);
      const spaced = /(\d+(?:\.\d+)?)\s*$/.exec(text);
      const end = text.trimEnd().length;
      const start = trailingNumberStart(text, end);
      return trailingNumberStart(text) !== (plain?.index ?? null) || start !== (spaced?.index ?? null) ||
        (start !== null && text.slice(start, end) !== spaced![1]);
    });
    expect(differ).toEqual([]);
  });
});
