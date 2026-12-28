/** The signs that work on what follows them and have no box for it: ∫, ∑, ∏, lim and d/dx. */

/** ∫, ∬, ∭, ∮, lim, ∑ and ∏, before any bounds. */
export const OPERATOR_SIGN_SOURCE = String.raw`\\(?:i{1,3}nt|oint|lim|sum|prod)(?![A-Za-z])`;
const POWER = String.raw`(?:\^(?:\{[^{}]*\}|\d))?`;
/** `\frac{d}{dx}`, `\frac{d^{2}}{dx^{2}}`, `\frac{\partial}{\partial x}`, `\frac{d}{d{}}`: not yet of anything. */
export const DERIVATIVE_SOURCE = String.raw`\\frac\{(d|\\partial)\s*${POWER}\}\{\1\s*(?:[A-Za-z]|\{[A-Za-z]?\})${POWER}\}`;
/** A box ending on a sign still of nothing: "2 + ∫", "d/dx". */
const ENDS_ON_SIGN = new RegExp(String.raw`(?:${OPERATOR_SIGN_SOURCE}|${DERIVATIVE_SOURCE})\s*$`);

/** `box`, one box's text, ends on a sign with nothing after it to work on. */
export function endsOnWaitingSign(box: string): boolean {
  return ENDS_ON_SIGN.test(box);
}
