import { displayDollarPairEnd } from "@/lib/markdown/displayDollars";
import { codeSpanOpensWithin, escapedAt, readInlineCodeSpan } from "@/lib/markdown/inlineCode";
import { proseWordCount } from "@/lib/math/proseWords";
import { latexHasNestedMathView, latexHasStackedFrac, restoreMathEscapes } from "@/lib/math/text";

export type InlineMathPart = { type: "text" | "math"; value: string };

const SPACED_AMOUNT = /[ \t]+\d/y;

/**
 * The `$` at `dollar` starts an amount, so it cannot close the span holding
 * `body` (pandoc: a closing `$` has no digit after it and no space before
 * it). That is a digit right after it, or, after a body that is itself a
 * price, a space on both sides and then a digit: "$38.40 = $ 19.20". A
 * padded formula keeps its closer: "Let $ x = 2 $ 3 times".
 */
function dollarOpensPrice(text: string, dollar: number, body: string): boolean {
  if (/\d/.test(text[dollar + 1] ?? "")) return true;
  if (!/\s/.test(text[dollar - 1] ?? "") || !/^\s*\d/.test(body)) return false;
  SPACED_AMOUNT.lastIndex = dollar + 1;
  return SPACED_AMOUNT.test(text);
}

/** A variable (`$2 x$`) or a function (`$2 sin x$`) after a leading number. */
const MATH_WORD = /^[a-z]$|^(?:sin|cos|tan|sec|csc|cot|log|ln|exp|lim|max|min)$/i;
/** An amount, maybe with a scale ("1.5M") or a rate ("30/day"), then a
 * clause break or a word. An exclamation mark is a factorial only where the span ends or
 * maths goes on, an operator or "=": `$4!$`, `$4! + 3!$` (the owner's phone, 2026-11-11,
 * drew "$4!$" as source). Followed by anything else, a number, a word, a dollar or a
 * bracket, it ends a price's clause: "$5! 10 left, $x$", "$5! I paid, so $x$". A space is
 * in the set so a run of spaces is read whole. */
const PRICE_LEAD =
  /^\d[\d,.]*(?:[kKmMbB]|\/[A-Za-z]+)?(?:[;:?](?:\s|$)|!\s+(?![\s=+\-−×÷*/·^<>≤≥≠)])|\s+([A-Za-z]+)(.*))/;

/**
 * A ratio, read whole: numbers joined by colons and nothing else, its closing dollar after
 * the last number ("$9: 12: 15$", "$ 3 : 4 $"). Read from its first colon, "$9: 12: 15 $ is
 * the $ 3: 4: 5$" was a price, "$9:" (2026-11-13); a price before a colon and words stays
 * one ("$60: 3 of us, so $x = 20$").
 */
const RATIO = /^\d[\d,.]*(?:\s*:\s*\d[\d,.]*)+$/;

/** A ratio, read whole (`RATIO`); twin: the API's `inline_code.is_ratio`. */
export function isRatio(body: string): boolean {
  return RATIO.test(body.trim());
}

/**
 * A body that opens with an amount and goes on in words is a price that the
 * next dollar on the line would wrongly close: "$10; $x=2$", "$5 and $x$",
 * "$80/night for $n$ nights", "$100 a week for $w$ weeks". A TeX command
 * makes it maths: `$4! = 4 \times 3$`.
 */
function priceBody(value: string): boolean {
  // The live tail has swapped every backslash for a marker by now.
  if (/\\[A-Za-z]/.test(restoreMathEscapes(value)) || isRatio(value)) return false;
  // A span padded on its left ("$ 4! $") is read without its padding: the space before
  // its closer is padding, not the space after a price's "!" ("$5! $x$").
  const body = /^\s/.test(value) ? value.trim() : value.trimStart();
  const lead = PRICE_LEAD.exec(body);
  if (!lead) return false;
  const [, word, rest = ""] = lead;
  if (word === undefined || !MATH_WORD.test(word)) return true;
  // "a" reads as a variable; the prose after it does not.
  return proseWords(rest) >= 2;
}

/** Words of three letters or more that are not maths ("left", "then"; not "sin"). */
function proseWords(text: string): number {
  return proseWordCount(text, { mathWords: MATH_WORD });
}

/** Something a formula is made of, in any script; "–" (a price range's dash) is none. */
const FORMULA_CHAR = /[\p{L}\p{N}\\∞]/u;

/**
 * A price range's first tier, "Burmese, $–$$": a pair around no letter, digit or command whose
 * closer runs on into more dollars. A symbol alone between two dollars is still maths ("flip
 * $<$ to $>$", "the $\pm$ sign"), as it was before ranges were read.
 */
function opensPriceRangePair(text: string, end: number, value: string): boolean {
  return text[end + 1] === "$" && !FORMULA_CHAR.test(restoreMathEscapes(value));
}

/** A dollar beside another is part of a run of them ("$$", a tier). */
function inDollarRun(text: string, dollar: number): boolean {
  return text[dollar + 1] === "$" || text[dollar - 1] === "$";
}

/** A lone `$` that opens a price range, `$–$$` or `$ - $$`: it opens no formula either. */
export function startsPriceRange(text: string, dollar: number): boolean {
  if (text[dollar] !== "$" || inDollarRun(text, dollar)) return false;
  let at = dollar + 1;
  while (text[at] === " " || text[at] === "\t") at += 1;
  if (!"-–—".includes(text[at] ?? "x")) return false;
  at += 1;
  while (text[at] === " " || text[at] === "\t") at += 1;
  return text[at] === "$";
}

/** A complete, explicit math span. Currency and escaped dollars stay literal,
 * and a pair never reaches across an inline code span: markdown-it cuts the
 * code out first, so `$` on either side of it are two lone dollars. */
export function readInlineMathSpan(
  text: string,
  start: number,
  display = false,
): { value: string; end: number } | null {
  const opener = text.startsWith("\\(", start) ? "\\("
    : display && text.startsWith("\\[", start) ? "\\["
      : display && text.startsWith("$$", start) ? "$$"
        : text[start] === "$" && text[start - 1] !== "$" && text[start + 1] !== "$" ? "$" : null;
  if (!opener) return null;
  // Check escaping only at an actual opener, not at every character of a
  // backslash run while callers scan the live text one character at a time.
  if (escapedAt(text, start)) return null;
  if (opener === "$$") {
    // Display dollars are read as every reader reads them: "$$–$$$" is a price range.
    const pairEnd = displayDollarPairEnd(text, start);
    const value = pairEnd == null ? "" : text.slice(start + 2, pairEnd - 2);
    return value.trim() ? { value: value.trim(), end: pairEnd! } : null;
  }
  const closer = opener === "\\(" ? "\\)" : opener === "\\[" ? "\\]" : opener;
  let end = text.indexOf(closer, start + opener.length);
  while (end >= 0 && escapedAt(text, end)) end = text.indexOf(closer, end + closer.length);
  if (end < 0) return null;
  const value = text.slice(start + opener.length, end);
  if (!value.trim() || (opener === "$" && (value.includes("\n") || opensPriceRangePair(text, end, value)))) {
    return null;
  }
  if (codeSpanOpensWithin(text, start + opener.length, end)) return null;
  // "$5 and $10" contains two prices, not a math span ending before "10".
  if (opener === "$" && dollarOpensPrice(text, end, value)) return null;
  // Do not pair a price with a later formula's opener: "$10; $x=2$".
  if (opener === "$" && priceBody(value)) return null;
  return { value: value.trim(), end: end + closer.length };
}

function looksLikeEnglishMathSpan(inner: string): boolean {
  const source = restoreMathEscapes(inner);
  if (/\\[a-zA-Z]+/.test(source)) return false;
  // Words inside a subscript or superscript (`W_{lost}`, `W_{out}`) are labels, not prose.
  return proseWordCount(source, { drop: [/[_^]\{[^{}]*\}/g] }) >= 2;
}

type InlineMathSpan = { start: number; end: number; value: string };

/** Every formula of a text, in order, its `$` included: never code or currency. */
export function inlineMathSpans(text: string, display = false): InlineMathSpan[] {
  const spans: InlineMathSpan[] = [];
  for (let i = 0; i < text.length;) {
    if (text[i] === "`") {
      // A complete code span is code. An unpaired tick is a literal tick and
      // must not hide the maths after it.
      let runEnd = i + 1;
      while (text[runEnd] === "`") runEnd += 1;
      i = readInlineCodeSpan(text, i) ?? runEnd;
      continue;
    }
    const span = readInlineMathSpan(text, i, display);
    if (span) spans.push({ start: i, ...span });
    i = span?.end ?? i + 1;
  }
  return spans;
}

/** Split prose without interpreting inline code or currency as mathematics. */
export function splitInlineMath(text: string): InlineMathPart[] {
  const parts: InlineMathPart[] = [];
  let last = 0;
  for (const span of inlineMathSpans(text)) {
    if (span.start > last) parts.push({ type: "text", value: text.slice(last, span.start) });
    // Prose-looking spans are shown as text: restore their placeholders so no private-use character reaches the reader.
    parts.push(looksLikeEnglishMathSpan(span.value)
      ? { type: "text", value: restoreMathEscapes(span.value) }
      : { type: "math", value: span.value });
    last = span.end;
  }
  if (last < text.length) parts.push({ type: "text", value: text.slice(last) });
  return parts.length ? parts : [{ type: "text", value: text }];
}

const NESTED_MATH_COMMAND_RE =
  /\\(?:sqrt|xcancel|bcancel|cancel|overline|underline|widehat|widetilde|overrightarrow|overleftarrow|hat|vec|bar|ddot|dot|tilde)(?![A-Za-z])|\^\{[^{}]*\/[^{}]*\}/;

/**
 * A markdown run needs a View host when a math span draws a nested View.
 * Prose carets (`a^2`) and dunder names (`__init__`) stay in Text.
 */
export function markdownHasNestedMathView(text: string): boolean {
  const source = restoreMathEscapes(text);
  if (latexHasStackedFrac(source) || NESTED_MATH_COMMAND_RE.test(source)) return true;
  return splitInlineMath(source).some(
    (part) => part.type === "math" && latexHasNestedMathView(part.value),
  );
}
