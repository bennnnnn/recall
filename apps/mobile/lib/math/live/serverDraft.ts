/** Which calculator drafts are worth asking the server: whole, and more than a number. */

/** The server reads no longer one. */
const MAX_DRAFT = 400;
/** A box still empty (`\frac{1}{}`, `\sin()`), or an operation with nothing after it yet. */
const UNFINISHED = /\{\s*\}|\(\s*\)|\[\s*\]|(?:[+\-*/^_,(<>]|\\(?:times|div|cdot|pm|leq?|geq?|neq?|bmod|to))\s*$/;
/** A letter, a relation, a command or a power (`(-4)^{0.5}` is 2i): what the phone's own reader may leave to the server. */
const ASKS = /[A-Za-z=<>^]/;

/** What stands before a bar and is no value yet, so the bar opens. */
const NO_VALUE = /(?:^|[+\-*/^_,(<>=[{|]|\\(?:times|div|cdot|pm|mp|bmod|leq?|geq?|neq?))$/;

/** Every `|` that opens is closed after a value: an empty `||` is not, and `|x||x|` is two. */
function barsClose(math: string): boolean {
  const parts = math.replace(/\\(?:left|right)(?![A-Za-z])|\\[,;:! ]|\s/g, "").split("|");
  let open = 0;
  let before = "";
  for (const part of parts.slice(0, -1)) {
    before += part;
    const closes = open > 0 && !NO_VALUE.test(before);
    open += closes ? -1 : 1;
    before = closes ? ")" : "|";
  }
  return open === 0;
}

/** The maths of a draft that is one formula and complete enough to ask about, or `null`. */
export function draftToAsk(input: string): string | null {
  const math = /^\s*\$([^$]+)\$\s*$/.exec(input)?.[1]?.trim();
  if (!math || math.length > MAX_DRAFT || math.length < 2) return null;
  return ASKS.test(math) && !UNFINISHED.test(math) && barsClose(math) ? math : null;
}
