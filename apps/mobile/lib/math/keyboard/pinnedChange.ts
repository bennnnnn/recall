import { nativeEditRange } from "@/lib/math/keyboard/composerChange";
import { spliceMathBackspace } from "@/lib/math/keyboard/draftSlots";
import type { TextSelection } from "@/lib/math/keyboard/symbols";

/** A formula's `$`, `$$`, `\(` or `\[` and what ends it: where it stands, and whether it opens. */
type Delimiter = { start: number; end: number; opens: boolean };

/** Up to the next `$`, an escaped one passed over. */
const BODY = /(?:\\[\s\S]|[^$\\])*/y;
/** What only maths holds: a command, a box or a power. */
const MATHS = /\\[A-Za-z]|[{}^]/;

function bodyAt(text: string, at: number): string {
  BODY.lastIndex = at;
  return BODY.exec(text)?.[0] ?? "";
}

/**
 * The `$` before `from` opens no formula: a `$$` with no second one, or a price's. A price starts
 * with a digit and holds no maths, and the next `$` opens the formula after it: a space before
 * that `$` and none after ("$5 for $x$"; a closing `$` stands the other way round, "$5 kg$ and"),
 * or maths right after it, which never stands outside its own marks ("$5$\pi$", "$5$x$"; a sign
 * alone is no formula: "$1$+$x$" is two of them and a plus).
 */
function opensNothing(text: string, from: number, width: number): boolean {
  if (width === 1 && !/\d/.test(text[from] ?? "")) return false;
  const body = bodyAt(text, from);
  const next = from + body.length;
  if (width === 2) return !text.startsWith("$$", next);
  if (MATHS.test(body) || /^(?:$|[\s$]|\\[([])/.test(text.slice(next + 1, next + 3))) return false;
  if (/\s$/.test(body)) return true;
  const beyond = bodyAt(text, next + 1);
  return MATHS.test(beyond) || (/[A-Za-z\d].*\S$|[A-Za-z\d]$/.test(beyond) && text[next + 1 + beyond.length] === "$");
}

/**
 * The marks round a draft's formulas, in order: `$$` is one mark only where it opens a formula or
 * closes one it opened. An escaped `$` is none, nor a last one that closes nothing ("costs 5$").
 * The composer draws maths whatever marks stand round it, so this is looser than the prose
 * reader: `$x$$y$` is two formulas, `$x$5` a formula and a digit.
 */
function mathDelimiters(text: string): Delimiter[] {
  const found: Delimiter[] = [];
  let closer = "";
  for (let i = 0; i < text.length; i += 1) {
    if (closer && text.startsWith(closer, i)) {
      found.push({ start: i, end: i + closer.length, opens: false });
      i += closer.length - 1;
      closer = "";
    } else if (text[i] === "\\") {
      const ends = { "(": "\\)", "[": "\\]" }[text[i + 1] ?? ""];
      if (!closer && ends && text.includes(ends, i + 2)) {
        found.push({ start: i, end: i + 2, opens: true });
        closer = ends;
      }
      i += 1;
    } else if (!closer && text[i] === "$") {
      const width = text[i + 1] === "$" ? 2 : 1;
      if (!opensNothing(text, i + width, width)) {
        found.push({ start: i, end: i + width, opens: true });
        closer = "$".repeat(width);
      }
      i += width - 1;
    }
  }
  return closer ? found.slice(0, -1) : found;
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
