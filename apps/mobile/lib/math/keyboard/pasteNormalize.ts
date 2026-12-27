/** What a paste into the composer is: words, maths, or perhaps an image. */

import { nativeEditRange } from "@/lib/math/keyboard/composerChange";
import { isMathLike } from "@/lib/math/normalizeImplicit";
import { proseWordCount } from "@/lib/math/proseWords";

export const PASTE_GROWTH_MIN = 6;
/** Ordinary typing / autocorrect stays under this; a real paste is larger. */
const PASTE_CLIPBOARD_PROBE_MIN = 40;

export const MATH_GLYPH_RE =
  /[½⅓⅔¼¾⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞√∛∜×÷±∓≤≥≠≈∞π·⋅∗∕⁄−²³¹⁰⁴⁵⁶⁷⁸⁹⁺⁻₀-₉]/;

/** Enough English words that a paste is a word problem, not a formula. */
const PROSE_WORD_MIN = 8;

/**
 * True for homework / chat prose that happens to contain a unit or ².
 * Keep this off the math-wrap / math-preview path.
 */
export function isMostlyProsePaste(text: string): boolean {
  return proseWordCount(text) >= PROSE_WORD_MIN;
}

export function shouldProbeClipboardForImagePaste(delta: string): boolean {
  if (delta.length >= PASTE_CLIPBOARD_PROBE_MIN) return true;
  return MATH_GLYPH_RE.test(delta) && delta.length >= PASTE_GROWTH_MIN;
}

export function pastedDeltaLooksLikeMath(delta: string): boolean {
  const s = delta.trim();
  if (s.length < 1) return false;
  if (/\*\*|__/.test(s)) return false;
  if (/\$[^$\n]+\$/.test(s) || /```math\b/i.test(s)) return true;
  if (MATH_GLYPH_RE.test(s)) return true;
  if (isMathLike(s) && /[=+\-^√\\]/.test(s)) return true;
  return false;
}

/** Longest common prefix/suffix → inserted middle. Null if not a paste-sized insert. */
export function extractInsertedDelta(prev: string, next: string): string | null {
  if (next.length <= prev.length) return null;
  const inserted = nativeEditRange(prev, next)?.added ?? "";
  if (inserted.length < 1) return null;
  if (inserted.length < PASTE_GROWTH_MIN && !pastedDeltaLooksLikeMath(inserted)) {
    return null;
  }
  return inserted;
}
