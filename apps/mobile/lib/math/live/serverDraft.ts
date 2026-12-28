/** Which calculator drafts are worth asking the server (whole, and more than a number), and which are not finished. */

import { OPERATOR_SIGN_SOURCE } from "@/lib/math/keyboard/operatorSigns";

/** The server reads no longer one. */
const MAX_DRAFT = 400;
/** A box still empty (`\frac{1}{}`, `\sin()`), or an operation with nothing after it yet. */
const UNFINISHED = /\{\s*\}|\(\s*\)|\[\s*\]|(?:[+\-*/^_,(<>]|\\(?:times|div|cdot|pm|mp|leq?|geq?|neq?|bmod|to))\s*$/;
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

const formula = (input: string): string | undefined => /^\s*\$([^$]+)\$\s*$/.exec(input)?.[1]?.trim();

/** What needs a value before it, so none may open a draft or follow another sign (`\times 3`, `4+\div 2`). */
const JOINS = String.raw`(?:[*/=<>^]|\\(?:times|div|cdot|bmod|leq?|geq?|neq?)(?![A-Za-z]))`;
const NOTHING_BEFORE = new RegExp(String.raw`(?:^|[(\[{+\-*/]|\\(?:times|div|cdot|pm|mp|bmod)(?![A-Za-z]))\s*${JOINS}|\{\s*\\to(?![A-Za-z])`);
/** Signs that need something after them, at a draft's end (`x\in`) or before a box or bracket closes (`(4+)`, `2^{-}`, `x\to }`). */
const SIGN_WORDS = String.raw`\\(?:times|div|cdot|pm|mp|bmod|to|leq?|geq?|neq?|approx|equiv|cong|sim|in|notin|subseteq|subset|cup|cap|Rightarrow|Leftrightarrow)`;
const NOTHING_AFTER = new RegExp(String.raw`(?:[+\-*/^_,<>=:]|${SIGN_WORDS})\s*[)\]}]|(?::|${SIGN_WORDS})\s*$`);
const BOX = String.raw`\{(?:[^{}]|\{[^{}]*\})*\}`;
/** ∫, lim, ∑, ∏ or d/dx with nothing to work on. */
const NOTHING_UNDER = new RegExp(
  String.raw`(?:${OPERATOR_SIGN_SOURCE}(?:\s*[_^]${BOX})*|` +
    String.raw`\\frac\{(?:d|\\partial)\s*(?:\^${BOX})?\}\{(?:d|\\partial)\s*(?:[A-Za-z]|\{[A-Za-z]\})(?:\^${BOX})?\})\s*$`,
);
/** The `^{+}` of a limit from one side (`\to {0}^{+}`): whole as it stands. */
const LIMIT_SIDE = /(\\to(?:[^{}^]|\{(?:[^{}]|\{[^{}]*\})*\})*)\^\{\s*[+\-]\s*\}/g;

/** The rows of a system as boxes alone; floor, ceiling and set braces as plain brackets, so one check reads them all; `\right.` closes a brace with no mark. */
const plainBrackets = (math: string) =>
  math.replace(/\\(?:begin|end)\{cases\}|\\\\/g, "").replace(/\\(?:lfloor|lceil)(?![A-Za-z])|\\\{/g, "(").replace(/\\(?:rfloor|rceil)(?![A-Za-z])|\\\}|\\right\s*\./g, ")");

/** As many brackets close as open, and none before it opens (`[0,1)` counts as one pair). */
function bracketsClose(math: string): boolean {
  let open = 0;
  for (const c of math) {
    if (c === "(" || c === "[") open += 1;
    if (c === ")" || c === "]") open -= 1;
    if (open < 0) return false;
  }
  return open === 0;
}

const ROW_ASKS = /(=(?:(?!\\\\)[^=])*[^=<>\s])\s*=(\}?\s*\\end\{cases\})/;

/**
 * A draft that can have no answer as it stands, for the page to say so: an empty box, a sign with
 * nothing beside it (`4+`), a bracket or bar still open. A whole draft nobody can work is not one.
 */
export function isUnfinished(input: string): boolean {
  const written = formula(input);
  if (!written) return false;
  // `3+4=` asks for its value, and so does a second `=` at the end of a system's last row.
  const math = plainBrackets(written.replace(ROW_ASKS, "$1$2")).replace(/([^=<>\s])\s*=$/, "$1");
  return (
    UNFINISHED.test(math) || /\.(?:\}|$)/.test(math) || NOTHING_BEFORE.test(math) ||
    NOTHING_AFTER.test(math.replace(LIMIT_SIDE, "$1")) || NOTHING_UNDER.test(math) ||
    !bracketsClose(math) || !barsClose(math)
  );
}

/** The maths of a draft that is one formula and complete enough to ask about, or `null`. */
export function draftToAsk(input: string): string | null {
  const math = formula(input);
  if (!math || math.length > MAX_DRAFT || math.length < 2) return null;
  return ASKS.test(math) && !UNFINISHED.test(math) && barsClose(math) ? math : null;
}
