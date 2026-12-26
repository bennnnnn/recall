import { nativeEditRange } from "@/lib/math/keyboard/composerChange";
import { spliceMathBackspace } from "@/lib/math/keyboard/draftSlots";
import type { TextSelection } from "@/lib/math/keyboard/symbols";

/** A formula's `$` or `$$`, where it stands and whether it opens the maths. */
type Delimiter = { start: number; end: number; opens: boolean };

/**
 * The `$` round a draft's formulas, in order: `$$` is one mark only where it opens a formula or
 * closes one it opened. An escaped `$` is none, nor a last one that closes nothing ("costs 5$").
 */
function mathDelimiters(text: string): Delimiter[] {
  const found: Delimiter[] = [];
  let open = 0;
  for (let i = 0; i < text.length; i += 1) {
    if (text[i] === "\\") i += 1;
    else if (text[i] === "$") {
      const width = open || (text[i + 1] === "$" ? 2 : 1);
      found.push({ start: i, end: Math.min(i + width, text.length), opens: open === 0 });
      open = open ? 0 : width;
      i += width - 1;
    }
  }
  return open ? found.slice(0, -1) : found;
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
    const kept = /[^$\s]/.test(next.text) ? next.text : "";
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
