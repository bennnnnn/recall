import { nativeEditRange } from "@/lib/math/keyboard/composerChange";
import { spliceMathBackspace } from "@/lib/math/keyboard/draftSlots";
import { insideInlineMath } from "@/lib/math/keyboard/draftText";
import type { TextSelection } from "@/lib/math/keyboard/symbols";

/**
 * The phone's own Backspace in drawn maths, `count` characters of it (held, it takes a word at a
 * time): each is one press of the pad's, a symbol or an empty box whole. Its raw delete ate a
 * fraction's code piece by piece, and what was typed next was sent stuck to the rest
 * (`$\frac y+y=2y`, owner's chat, 2026-12-26). Words beside the maths lose their characters.
 */
function backspaceDrawn(text: string, caret: number, count: number): { text: string; caret: number } {
  const kept = text.length - count;
  while (caret > 0 && text.length > kept) {
    const afterDollar = text[caret - 1] === "$" && text[caret - 2] !== "\\";
    if (afterDollar && insideInlineMath(text, caret)) {
      caret -= 1; // The formula's start is stepped over: its `$` stays with it.
      continue;
    }
    if (afterDollar) caret -= 1;
    if (!insideInlineMath(text, caret)) {
      text = text.slice(0, caret - 1) + text.slice(caret);
      caret -= 1;
      continue;
    }
    if (text[caret - 1] === "$") continue;
    const next = spliceMathBackspace(text, { start: caret, end: caret });
    if (next.text === text && next.selection.start === caret) break;
    text = next.text;
    caret = next.selection.start;
    // A formula emptied beside words goes with its two `$`.
    const open = text.lastIndexOf("$$", caret);
    if (open !== -1 && open >= caret - 2 && insideInlineMath(text, open + 1)) {
      text = text.slice(0, open) + text.slice(open + 2);
      caret = open;
    }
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
    if (!added && at + removed.length === pinStart) return backspaceDrawn(prev, pinStart, removed.length);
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
