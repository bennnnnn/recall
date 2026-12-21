/**
 * A cleared composer that iOS autocorrect fills again.
 *
 * Send clears the field, then dismisses the keyboard. Dismissing commits the keyboard's
 * pending correction of the text it still remembers, and that arrives as a typed change
 * after the clear: "im in indianapolis" came back as "I'm in Indianapolis", or as the
 * half "I'm in ", and was sent again with the next message. Such a change is dropped for
 * a moment after a send's clear, until the field takes focus again. The keyboard is going
 * down then, so the user isn't typing.
 */

export const SEND_ECHO_MS = 800;

export type ClearedText = { text: string; at: number };

function words(text: string): string[] {
  const normalized = text.toLocaleLowerCase().replace(/[‘’]/g, "'").trim();
  return normalized ? normalized.split(/\s+/) : [];
}

/**
 * Longer than any word a keyboard corrects: autocorrect offers dictionary words (the longest
 * in common use run under 30 letters), never a rewrite of a pasted run of characters. Past it
 * no edit distance is counted, so the check stays a few hundred steps whatever was sent.
 */
const MAX_CORRECTED_WORD = 32;

/** Edits between two words (insert, delete, replace), or more than ``cap`` once past it. */
function editsBetween(a: string, b: string, cap: number): number {
  if (Math.abs(a.length - b.length) > cap) return cap + 1;
  let row = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i += 1) {
    const next = [i];
    for (let j = 1; j <= b.length; j += 1) {
      next[j] = Math.min(row[j] + 1, next[j - 1] + 1, row[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
    row = next;
  }
  return row[b.length];
}

/**
 * ``fixed`` reads as autocorrect's fix of ``typed`` ("teh" → "the", "thanx" → "thanks", "yess"
 * → "yes"). Its first letter alone is no fix: that is the user typing it again ("h" after
 * "hey"). Only one letter can be: every key the user types and keeps ends the echo's window
 * (`typeInput`), so a longer start of the word is the keyboard's.
 */
function correctionOf(typed: string, fixed: string): boolean {
  if (typed.length > MAX_CORRECTED_WORD || fixed.length > MAX_CORRECTED_WORD) return false;
  if (fixed.length === 1 && typed.startsWith(fixed)) return false;
  const cap = Math.max(2, Math.ceil(typed.length / 3));
  return typed[0] === fixed[0] && editsBetween(typed, fixed, cap) <= cap;
}

/** True when ``text`` is the keyboard giving back ``cleared``, not the user typing. */
export function isSendEcho(cleared: ClearedText | null, text: string, now: number): boolean {
  if (!cleared || now - cleared.at > SEND_ECHO_MS) return false;
  const was = words(cleared.text);
  const echo = words(text);
  if (echo.length === 0 || echo.length > was.length) return false;
  const same = echo.filter((word, index) => word === was[index]).length;
  // The half it remembered ("I'm in "), whole words of it, or the whole with a word or two
  // corrected. A part of a word ("h" of "hello there") is the user typing.
  if (same === echo.length) return true;
  if (echo.length !== was.length) return false;
  if (was.length >= 3) return same >= Math.ceil(was.length * 0.6);
  // A message of one or two words comes back with one word fixed ("thanx" → "Thanks",
  // "thx teh" → "thx the"); a word that is no fix of the sent one is a new message.
  return same === was.length - 1 && echo.every((word, index) => word === was[index] || correctionOf(was[index], word));
}
