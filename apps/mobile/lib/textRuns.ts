/**
 * Runs of characters at a string's end, found by walking back from the end.
 *
 * A pattern anchored at the end, such as `/[ \t]+$/` or `/(\d+)\s*$/`, is tried from every
 * position: a long run that stops short of the end (a reply's tab-indented line, a row of
 * digits before a letter) is scanned again from each of its characters, quadratic in its
 * length. These walk it once, and give what the pattern's leftmost match gave.
 */

const SPACE = /\s/;

/** Whether `ch` is one character a regex's `\s` matches (what `trimEnd` removes). */
export function isSpaceChar(ch: string): boolean {
  return SPACE.test(ch);
}

/** Where the run of characters `inRun` accepts that ends at `end` begins (`end` when none). */
export function trailingRunStart(text: string, inRun: (ch: string) => boolean, end = text.length): number {
  let start = end;
  while (start > 0 && inRun(text[start - 1]!)) start -= 1;
  return start;
}

/** `text` without the run of characters `inRun` accepts at its end: `replace(/[…]+$/, "")`. */
export function trimTrailing(text: string, inRun: (ch: string) => boolean): string {
  return text.slice(0, trailingRunStart(text, inRun));
}

const isDigit = (ch: string) => ch >= "0" && ch <= "9";

/**
 * A number (`12`, `3.5`) that ends at `end`, as `/\d+(?:\.\d+)?$/` reads it from the left:
 * `1.2.3` ends on `2.3`, `.5` on `5`.
 */
export function trailingNumberStart(text: string, end = text.length): number | null {
  const digits = trailingRunStart(text, isDigit, end);
  if (digits === end) return null;
  if (text[digits - 1] !== ".") return digits;
  const whole = trailingRunStart(text, isDigit, digits - 1);
  return whole < digits - 1 ? whole : digits;
}
