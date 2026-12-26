import { readInlineMathSpan } from "@/lib/markdown/inlineMath";
import { nativeEditRange } from "@/lib/math/keyboard/composerChange";
import { spliceMathBackspace } from "@/lib/math/keyboard/draftSlots";
import type { TextSelection } from "@/lib/math/keyboard/symbols";

/** A formula's `$`, `$$` or `\(` and what ends it: where it stands, and whether it opens. */
type Delimiter = { start: number; end: number; opens: boolean };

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
  const price = amount && /^[^\s$]/.test(text.slice(next + 1)) && text.includes("$", next + 1);
  return text[at] === "$" && body && !price && !isWords(body) && text.startsWith("$".repeat(width), next) ? next + width : null;
}

/** The marks round a draft's formulas, in order; an escaped `$` is none. */
function mathDelimiters(text: string): Delimiter[] {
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
 * The phone's own Backspace in drawn maths, `count` characters of it (held, it takes a word at a
 * time): each is one press of the pad's, a symbol or an empty box whole. Its raw delete ate a
 * fraction's code piece by piece, and what was typed next was sent stuck to the rest
 * (`$\frac y+y=2y`, owner's chat, 2026-12-26). Words beside the maths lose their characters.
 *
 * Every turn of the loop spends some of `count` or moves the caret back, so it always ends.
 */
function backspaceDrawn(text: string, caret: number, count: number): { text: string; caret: number } {
  let left = count;
  while (caret > 0 && left > 0) {
    const marks = mathDelimiters(text);
    const at = marks.findLastIndex((mark) => mark.start < caret);
    const mark = marks[at];
    if (mark && caret <= mark.end) {
      caret = mark.start; // A formula's own `$` is stepped over: it stays with the maths.
      continue;
    }
    const close = marks[at + 1];
    if (!mark?.opens || !close) {
      // `\$` whole: its `\` left behind would take the next formula's `$`.
      const width = text.slice(0, caret).endsWith("\\$") ? 2 : 1;
      text = text.slice(0, caret - width) + text.slice(caret);
      caret -= width;
      left -= width;
      continue;
    }
    // The formula alone: brackets in the words round it, "(see $x$)", are no box of its.
    const formula = text.slice(mark.start, close.end);
    const next = spliceMathBackspace(formula, { start: caret - mark.start, end: caret - mark.start });
    // At least one: a deletion that leaves a space in place (`\rceil2y`) is a press all the same.
    left -= Math.max(1, formula.length - next.text.length);
    // Emptied, it goes with its `$`.
    const kept = next.text.slice(mark.end - mark.start, close.start - close.end).trim() ? next.text : "";
    text = text.slice(0, mark.start) + kept + text.slice(close.end);
    caret = mark.start + (kept ? next.selection.start : 0);
  }
  return { text, caret };
}

/**
 * Parked TextInputs keep the OS caret in a LaTeX slot while the preview
 * caret is elsewhere. Replay the same insert/delete at `pin`.
 */
export function applyPinnedTextChange(
  prev: string,
  next: string,
  pin: TextSelection,
): { text: string; caret: number } {
  const range = nativeEditRange(prev, next);
  if (!range) return { text: next, caret: pin.start };
  const pinStart = Math.max(0, Math.min(pin.start, prev.length));
  const pinEnd = Math.max(pinStart, Math.min(pin.end, prev.length));
  const { at, removed, added } = range;
  const collapsed = pinStart === pinEnd;

  if (collapsed) {
    // Held to the whole text: of two `}` in a row, either may look like the one deleted.
    const backspaced = prev.slice(0, Math.max(0, pinStart - removed.length)) + prev.slice(pinStart);
    if (!added && next === backspaced) return backspaceDrawn(prev, pinStart, removed.length);
    const insertAtPin = added.length > 0 && removed.length === 0 && at === pinStart;
    const deleteAtPin = added.length === 0 && removed.length > 0 && at === pinStart;
    if (insertAtPin || deleteAtPin) {
      return { text: next, caret: at + added.length };
    }
    if (added.length > 0 && removed.length === 0) {
      const text = prev.slice(0, pinStart) + added + prev.slice(pinEnd);
      return { text, caret: pinStart + added.length };
    }
    if (!added) return backspaceDrawn(prev, pinStart, removed.length);
  } else if (at === pinStart && at + removed.length === pinEnd) {
    return { text: next, caret: at + added.length };
  }

  const text = prev.slice(0, pinStart) + added + prev.slice(pinEnd);
  return { text, caret: pinStart + added.length };
}
