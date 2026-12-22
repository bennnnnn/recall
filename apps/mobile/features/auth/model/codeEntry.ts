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
  const pasted = [pastedAt(before, text, selection), pastedBefore(before, text, cursor)]
    .map((run) => run?.replace(/\D/g, "") ?? "")
    .find((run) => run.length >= CODE_LENGTH);
  if (pasted) return pasted.slice(0, CODE_LENGTH);
  // Some keyboards report the new cursor after replacing a selection.
  if (selection.start === selection.end && cursor > before.length && selection.end <= typed.length) {
    const left = text.slice(0, cursor).replace(/\D/g, "");
    const prefix = left.slice(0, -CODE_LENGTH);
    const suffix = text.slice(cursor);
    if (left.length >= CODE_LENGTH && before.startsWith(prefix) && before.endsWith(suffix) &&
      prefix.length + suffix.length <= before.length) return left.slice(-CODE_LENGTH);
  }
  // A digit typed into a full code (kept after a refusal that did not clear it) changes
  // nothing: it would make a code nobody typed and send it (review of #3199).
  if (before.length >= CODE_LENGTH) return before;
  return digits.slice(0, CODE_LENGTH);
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

/** The run put in at `selection` as it was before the change (what it replaced gone). */
function pastedAt(before: string, text: string, selection: CodeSelection): string | null {
  const start = Math.min(selection.start, selection.end);
  const keptAfter = before.length - Math.max(selection.start, selection.end);
  if (start < 0 || keptAfter < 0 || start + keptAfter > text.length) return null;
  return text.slice(start, text.length - keptAfter);
}

/** The run that ends at the cursor after the change (nothing was selected). */
function pastedBefore(before: string, text: string, end: number): string | null {
  const length = text.length - before.length;
  if (length <= 0 || end - length < 0 || end > text.length) return null;
  return text.slice(end - length, end);
}
