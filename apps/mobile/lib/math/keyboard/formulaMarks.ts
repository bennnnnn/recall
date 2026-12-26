import { readInlineMathSpan } from "@/lib/markdown/inlineMath";

/** A formula's `$`, `$$` or `\(` and what ends it: where it stands, and whether it opens. */
export type Delimiter = { start: number; end: number; opens: boolean };

/** Up to the next `$`, an escaped one passed over. */
const BODY = /(?:\\[\s\S]|[^$\\])*/y;
/** What only maths holds: a command, a box or a power. */
const MATHS = /\\[A-Za-z]|[{}^]/;

function bodyAt(text: string, at: number): string {
  BODY.lastIndex = at;
  return BODY.exec(text)?.[0] ?? "";
}

/** What stands between two `$` is the words between two formulas or after a price ("$ and $", "$5 for $"). */
function isWords(body: string): boolean {
  return !MATHS.test(body) && /^\s|\s$/.test(body);
}

/** The composer draws a formula from the `$` at `at`. */
function opensFormula(text: string, at: number): boolean {
  return readInlineMathSpan(text, at) !== null && !isWords(bodyAt(text, at + 1));
}

/**
 * Where the formula opened by the `$` or `\(` at `at` ends, null where none opens. The composer's
 * own reader says, so Backspace goes by what is drawn. What it leaves as text is still a formula
 * where it is stuck to the next one or to a digit (`$x$$y$`, `$x$5`). A price is none: a digit
 * first and no maths, then a `$` that opens the next formula, a space before it or none after
 * ("$5 for $x$", "$5$\pi$"); one that ends a formula stands the other way round ("$5 kg$ and").
 */
function formulaEnd(text: string, at: number, width: number): number | null {
  const body = bodyAt(text, at + width);
  const next = at + width + body.length;
  const amount = width === 1 && /^\.?\d/.test(body) && !MATHS.test(body);
  const beyond = bodyAt(text, next + 1);
  const last = next + 1 + beyond.length;
  // "$5$\pi$": the maths ends at a `$` that opens nothing, so the one before it does.
  if (text[at] === "$" && amount && /^\S/.test(beyond) && MATHS.test(beyond) && text[last] === "$" && !opensFormula(text, last)) return null;
  const drawn = readInlineMathSpan(text, at)?.end;
  if (drawn !== undefined) return drawn;
  const after = text.slice(next + 1);
  const range = /[-–—]$/.test(body) && /^\d/.test(after); // "$5-$10"
  const price = amount && (range || (/^[^\s$]/.test(after) && after.includes("$")));
  return text[at] === "$" && body && !price && !isWords(body) && text.startsWith("$".repeat(width), next) ? next + width : null;
}

/** The marks round a draft's formulas, in order; an escaped `$` is none. */
export function mathDelimiters(text: string): Delimiter[] {
  const found: Delimiter[] = [];
  for (let i = 0; i < text.length; i += 1) {
    const slash = text[i] === "\\";
    if (text[i] !== "$" && !slash) continue;
    const width = slash || text[i + 1] === "$" ? 2 : 1;
    const end = slash && text[i + 1] !== "(" ? null : formulaEnd(text, i, width);
    if (end !== null) {
      found.push({ start: i, end: i + width, opens: true }, { start: end - width, end, opens: false });
    }
    i = (end ?? i + width) - 1;
  }
  return found;
}

/**
 * The caret stands in a formula, where a pad key needs no `$` of its own. One left open is a
 * formula still being typed (`$x+`), or a price ("I paid $5 for "), which none follows.
 */
export function isCursorInsideInlineMath(text: string, pos: number): boolean {
  const before = text.slice(0, Math.max(pos, 0));
  const last = mathDelimiters(text).findLast((mark) => mark.end <= before.length);
  if (last?.opens) return true;
  const rest = before.slice(last?.end ?? 0);
  const open = rest.match(/(?<!\\)\$/g)?.length ?? 0;
  return open % 2 === 1 && !/^\s?\.?\d/.test(rest.slice(rest.lastIndexOf("$") + 1));
}
