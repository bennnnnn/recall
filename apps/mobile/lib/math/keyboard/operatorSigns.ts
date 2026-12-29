/** The signs that work on what follows them and have no box for it: ∫, ∑, ∏, lim and d/dx. */

/** ∫, ∬, ∭, ∮, lim, ∑ and ∏, before any bounds. */
export const OPERATOR_SIGN_SOURCE = String.raw`\\(?:i{1,3}nt|oint|lim|sum|prod)(?![A-Za-z])`;
const POWER = String.raw`(?:\^(?:\{[^{}]*\}|\d))?`;
/** `\frac{d}{dx}`, `\frac{d^{2}}{dx^{2}}`, `\frac{\partial}{\partial x}`, `\frac{d}{d{}}`: not yet of anything. */
export const DERIVATIVE_SOURCE = String.raw`\\frac\{(d|\\partial)\s*${POWER}\}\{\1\s*(?:[A-Za-z]|\{[A-Za-z]?\})${POWER}\}`;
/** A `{…}`, boxes in it five deep: a bound may hold a root of a fraction. */
const BOX = Array.from({ length: 5 }).reduce<string>((inner) => String.raw`\{(?:[^{}]|${inner})*\}`, String.raw`\{[^{}]*\}`);
/** A sign with its bounds, and nothing after it where the draft or a box of it ends: "2 + ∫", "d/dx", "∑ⁿ". */
const NOTHING_UNDER = String.raw`(?:${OPERATOR_SIGN_SOURCE}(?:\s*[_^](?:${BOX}|\w))*|${DERIVATIVE_SOURCE})\s*`;
const ENDS_ON_SIGN = new RegExp(`${NOTHING_UNDER}$`);
/** The same anywhere in a draft, a box or bracket closing on it. */
const SIGN_OF_NOTHING = new RegExp(String.raw`${NOTHING_UNDER}(?:$|[)\]}])`);

/** `box`, one box's text, ends on a sign with nothing after it to work on. */
export function endsOnWaitingSign(box: string): boolean {
  return ENDS_ON_SIGN.test(box);
}

/** Some sign of `math` has nothing to work on. */
export function hasWaitingSign(math: string): boolean {
  return SIGN_OF_NOTHING.test(math);
}
