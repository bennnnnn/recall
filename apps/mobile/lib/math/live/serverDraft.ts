/** Which calculator drafts are worth asking the server: whole, and more than a number. */

/** The server reads no longer one. */
const MAX_DRAFT = 400;
/** A box still empty (`\frac{1}{}`, `\sin()`), or an operation with nothing after it yet. */
const UNFINISHED = /\{\s*\}|\(\s*\)|\[\s*\]|\|\s*\||(?:[+\-*/^_,(<>]|\\(?:times|div|cdot|pm|leq|geq|bmod|to))\s*$/;
/** A letter, a relation or a command: what the phone's own reader leaves to the server. */
const ASKS = /[A-Za-z=<>]/;

/** The maths of a draft that is one formula and complete enough to ask about, or `null`. */
export function draftToAsk(input: string): string | null {
  const math = /^\s*\$([^$]+)\$\s*$/.exec(input)?.[1]?.trim();
  if (!math || math.length > MAX_DRAFT || math.length < 2) return null;
  return ASKS.test(math) && !UNFINISHED.test(math) ? math : null;
}
