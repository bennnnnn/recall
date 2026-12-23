/** The emailed sign-in code's length. */
export const CODE_LENGTH = 6;

/** Where the cursor was, or what was selected, in the code field before a change. */
export type CodeSelection = { start: number; end: number };

/**
 * The code the field holds after a change: its digits, at most `CODE_LENGTH`. A full code
 * pasted into a field with digits already in it is the code: "0" then "042817" pasted made
 * "0042817", cut to "004281" and sent, spending a try on the wrong code (review of #3199). The
 * pasted run is what the change put at the cursor. `before` is the field's own digits, so
 * `selection` indexes it; the platforms differ on whether the selection event comes before the
 * text change or after it, so `selection` may be the cursor before the paste or after it.
 */
export function enteredCode(before: string, typed: string, selection: CodeSelection): string {
  const text = asciiDigits(typed);
  const digits = text.replace(/\D/g, "");
  if (digits.length <= CODE_LENGTH) return digits;
  // The old selection indexes the ASCII field. The new cursor indexes native UTF-16
  // text, where supplementary digits each occupy two code units before normalization.
  const cursor = asciiDigits(typed.slice(0, selection.end)).length;
  // A single extra key in a full field is never a replacement code. The
  // native cursor may already have advanced past the end of the old text.
  if (before.length === CODE_LENGTH && digits.length === CODE_LENGTH + 1 &&
      (pastedAt(before, text, selection)?.length === 1 || pastedBefore(before, text, cursor)?.length === 1)) {
    return before;
  }
  // Each reading of the change counts only when the text around its run is the field as it
  // was: "111111" with "042817" pasted before it and the new cursor reported first read the
  // old digits as the paste and sent nothing (review of #3199).
  const pasted = [
    pastedAt(before, text, selection),
    pastedBefore(before, text, cursor),
    replacedBefore(before, text, selection, cursor),
    changedRun(before, text),
  ]
    .map((run) => run?.replace(/\D/g, "") ?? "")
    .find((run) => run.length >= CODE_LENGTH);
  if (pasted) return pasted.slice(0, CODE_LENGTH);
  // An overflow without a full pasted run is not a code the user entered.
  return before;
}

const DIGIT = /\p{Nd}/u;

/**
 * `text` with each decimal digit of any script as its ASCII digit: a number pad typing the
 * locale's own digits (Devanagari ०४२८१७, Arabic-Indic, full-width) had every key stripped
 * (review of #3199). Unicode encodes every script's decimal digits as runs of ten from zero, so a
 * digit's value is its place in the digits before it.
 */
function asciiDigits(text: string): string {
  return text.replace(/\p{Nd}/gu, (digit) => {
    const point = digit.codePointAt(0) ?? 0;
    let zero = point;
    while (DIGIT.test(String.fromCodePoint(zero - 1))) zero -= 1;
    return String((point - zero) % 10);
  });
}

/** The run put in at `selection` as it was before the change (what it replaced gone), when
 * the text before and after it is the field's own. */
function pastedAt(before: string, text: string, selection: CodeSelection): string | null {
  const start = Math.min(selection.start, selection.end);
  const keptAfter = before.length - Math.max(selection.start, selection.end);
  if (start < 0 || keptAfter < 0 || start + keptAfter > text.length) return null;
  const kept = text.slice(0, start) + text.slice(text.length - keptAfter);
  if (kept !== before.slice(0, start) + before.slice(before.length - keptAfter)) return null;
  return text.slice(start, text.length - keptAfter);
}

/** The run that ends at the cursor after the change (nothing was selected), when the rest
 * is the field as it was. */
function pastedBefore(before: string, text: string, end: number): string | null {
  const length = text.length - before.length;
  if (length <= 0 || end - length < 0 || end > text.length) return null;
  if (text.slice(0, end - length) + text.slice(end) !== before) return null;
  return text.slice(end - length, end);
}

/** A code that ends at the cursor after the change, over a selection it replaced: some
 * keyboards report the new cursor after replacing one. The digits before the code and the
 * text after the cursor are the field's own, with the selection between them gone. */
function replacedBefore(
  before: string,
  text: string,
  selection: CodeSelection,
  cursor: number,
): string | null {
  if (selection.start !== selection.end || cursor < before.length || cursor > text.length) return null;
  const left = text.slice(0, cursor).replace(/\D/g, "");
  const prefix = left.slice(0, -CODE_LENGTH);
  const suffix = text.slice(cursor);
  if (left.length < CODE_LENGTH || prefix.length + suffix.length > before.length) return null;
  // A collapsed cursor cannot tell how many digits were selected. If the
  // candidate borrows unchanged leading digits, a short replacement would
  // spend a try on a guessed code. Keep the old field in that case.
  if (before[prefix.length] === left[prefix.length] &&
      changedRun(before, text).replace(/\D/g, "").length < CODE_LENGTH - 1) return null;
  return before.startsWith(prefix) && before.endsWith(suffix) ? left.slice(-CODE_LENGTH) : null;
}

/** Last, whatever the selection says: what the change put between the text it kept at the
 * start and at the end. */
function changedRun(before: string, text: string): string {
  let start = 0;
  while (start < before.length && before[start] === text[start]) start += 1;
  let end = 0;
  while (end < before.length - start && before[before.length - 1 - end] === text[text.length - 1 - end]) end += 1;
  return text.slice(start, text.length - end);
}
