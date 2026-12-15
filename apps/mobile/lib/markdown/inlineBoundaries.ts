/**
 * Put a visible word space outside closed inline Markdown tokens, and tidy a padded bold:
 * a closed bold padded inside its markers (`** nighttime zoomies**`, drawn with its stars)
 * loses those spaces, and a quote caught inside its opener moves out (`**" x**"` is
 * `"**x**"`); a power written out (`2 ** 3 ** 2`) stays.
 * The API's twin is apps/api/app/modules/chat/inline_boundaries.py;
 * docs/fixtures/presentation_cases.json holds both to the same output.
 * Fenced code, indented code, blockquotes, URLs, and math bodies stay intact.
 */

import { displayDollarPairEnd } from "@/lib/markdown/displayDollars";
import { codeSpanOpensWithin, escapedAt, readInlineCodeSpan } from "@/lib/markdown/inlineCode";
import { isRatio } from "@/lib/markdown/inlineMath";
import { leaveProseLine, PRICE_TIER } from "@/lib/markdown/markdownRegions";
import { ALNUM, charAt, LETTER, lastChar } from "@/lib/markdown/unicodeChars";
import { applyOutsideFences } from "@/lib/fence/scan";

const OPEN_PUNCT = new Set("([{\"“‘«".split(""));
const CLOSE_PUNCT = new Set(".,;:!?)]}\"”’»…—–/%".split(""));

function isCjk(char: string): boolean {
  const code = char.codePointAt(0) ?? 0;
  return (
    (code >= 0x3040 && code <= 0x30ff) ||
    (code >= 0x3400 && code <= 0x9fff) ||
    (code >= 0xac00 && code <= 0xd7af) ||
    (code >= 0x0e00 && code <= 0x0e7f) ||
    (code >= 0xf900 && code <= 0xfaff) ||
    (code >= 0x20000 && code <= 0x3ffff)
  );
}

/** Letters and digits in scripts that separate words with spaces (Ethiopic and
 * Arabic as much as Latin), so not only the scripts with a letter case. */
function needsWordSpace(char: string): boolean {
  if (!char || /\s/.test(char) || isCjk(char)) return false;
  return ALNUM.test(char);
}


function glueBefore(previous: string): boolean {
  if (!previous || /\s/.test(previous) || OPEN_PUNCT.has(previous)) return false;
  return needsWordSpace(previous);
}

function glueAfter(next: string): boolean {
  if (!next || /\s/.test(next) || CLOSE_PUNCT.has(next)) return false;
  // A following delimiter is another inline token, not punctuation.
  if ("$*`[".includes(next)) return true;
  return needsWordSpace(next);
}

function skipCommand(text: string, index: number): number {
  let cursor = index + 1;
  if (cursor < text.length && /[A-Za-z]/.test(text[cursor])) {
    while (cursor < text.length && /[A-Za-z]/.test(text[cursor])) cursor += 1;
  } else if (cursor < text.length) {
    cursor += 1;
  }
  return cursor;
}

function readUrl(text: string, index: number): number | null {
  if (
    !text.startsWith("https://", index) &&
    !text.startsWith("http://", index) &&
    !text.startsWith("www.", index)
  ) {
    return null;
  }
  let cursor = index;
  while (cursor < text.length && !/\s/.test(text[cursor])) cursor += 1;
  return cursor;
}

const PRICE_TIER_AT = new RegExp(PRICE_TIER.source, "y");

function readPriceTier(text: string, index: number): number | null {
  PRICE_TIER_AT.lastIndex = index;
  return PRICE_TIER_AT.test(text) ? PRICE_TIER_AT.lastIndex : null;
}

/** `$2$` (or `$2.$`): one number. Not "$5 and $10" (two prices) or "$5$10". */
function bareNumber(body: string, next: string | undefined): boolean {
  return /^\s*\d[\d,]*(?:\.\d*)?\s*$/.test(body) && !/\d/.test(next ?? "");
}

/**
 * End of the `$...$` span opening at `index`. A pair never reaches across an
 * inline code span (markdown-it reads the code first), and a bare number
 * (`$2$`) is a span: when it was skipped as a price, its closer opened a new
 * span with the next dollar on the line and padded `$2 $`.
 */
function readMath(text: string, index: number): number | null {
  if (escapedAt(text, index)) return null;
  if (text.startsWith("$$", index)) {
    // `$$` pairs as every reader pairs it (displayDollars.ts), on its own line here.
    const end = displayDollarPairEnd(text, index);
    if (end == null || text.slice(index, end).includes("\n")) return null;
    if (codeSpanOpensWithin(text, index + 2, end - 2)) return null;
    return end;
  }
  if (text[index] !== "$" || (index > 0 && text[index - 1] === "$")) return null;
  let from = index + 1;
  while (from < text.length) {
    const close = text.indexOf("$", from);
    if (close < 0 || text.slice(index + 1, close).includes("\n")) return null;
    if (escapedAt(text, close)) {
      from = close + 1;
      continue;
    }
    if (close + 1 < text.length && text[close + 1] === "$") return null;
    if (codeSpanOpensWithin(text, index + 1, close)) return null;
    const body = text.slice(index + 1, close);
    if (!body.trim()) return null;
    // A price, then a dollar before a digit: two prices. Padding
    // "$38.40 = $19.20" as maths saved "$ 19.20", which then read as maths.
    // Maths glued to a digit (`$a_n$2`) is still padded.
    if (/\d/.test(text[close + 1] ?? "") && /^\s*\d/.test(body)) return null;
    // "$2:3$" is a ratio, not a price: skipped, its closer opened "$ costs $" and padded it.
    if (/^\d/.test(body) && !/[\\=^_]/.test(body) && !bareNumber(body, text[close + 1]) && !isRatio(body)) {
      return null;
    }
    return close + 1;
  }
  return null;
}

function readLink(text: string, index: number): number | null {
  let cursor = index;
  if (text[cursor] === "!" && text[cursor + 1] === "[") cursor += 1;
  if (text[cursor] !== "[") return null;
  const close = text.indexOf("]", cursor + 1);
  if (close < 0 || text.slice(cursor + 1, close).includes("\n")) return null;
  if (text[close + 1] === "(") {
    const end = text.indexOf(")", close + 2);
    if (end < 0 || text.slice(close + 2, end).includes("\n")) return null;
    return end + 1;
  }
  if (text[close + 1] === "[") {
    const end = text.indexOf("]", close + 2);
    if (end < 0 || text.slice(close + 2, end).includes("\n")) return null;
    return end + 1;
  }
  return null;
}

function readBold(text: string, index: number): number | null {
  if (!text.startsWith("**", index)) return null;
  const markerLen = text.startsWith("***", index) ? 3 : 2;
  const close = text.indexOf("*".repeat(markerLen), index + markerLen);
  if (close < 0) return null;
  const inner = text.slice(index + markerLen, close);
  if (!inner.trim() || inner.includes("\n")) return null;
  return close + markerLen;
}

// A quote the model put inside a bold's opener and outside its closer, and the one that
// closes it: `**" nighttime zoomies**"` is `"**nighttime zoomies**"`.
const QUOTE_CLOSERS: Record<string, string> = { '"': '"', "\u201c": "\u201d", "\u2018": "\u2019" };
// What a power's operand starts or ends on: "2 ** 3 ** 2" is no bold padded with spaces.
const OPERAND_ENDS = new Set("0123456789=+-*/^<>%".split(""));
const TWO_LETTERS = /\p{L}\p{L}/u;

function wordInside(body: string): boolean {
  if (!body || OPERAND_ENDS.has(body[0]) || OPERAND_ENDS.has(body[body.length - 1])) return false;
  return TWO_LETTERS.test(body);
}

/** A bold's inside, between its markers, that is bold padded with spaces: one side padded
 * ("**Why this works: **"), or both around words. Spaced on both sides around no word, it is
 * a power written out ("2 ** 3 ** 2", "x ** y ** z"), left as written. */
export function paddedBold(inner: string, after = ""): boolean {
  const body = inner.replace(/^[ \t]+|[ \t]+$/g, "");
  return body !== "" && body !== inner && !aPower(inner, after);
}

/** Spaced inside both markers around no word, around a lone operand at an edge, or around
 * one word an operand follows ("base ** exp ** 2"): the inside of a power written out. */
function aPower(inner: string, after = ""): boolean {
  const body = inner.replace(/^[ \t]+|[ \t]+$/g, "");
  const both = /^[ \t]/.test(inner) && /[ \t]$/.test(inner);
  if (!both) return false;
  if (!wordInside(body) || operandEdge(body)) return true;
  return !/\s/.test(body) && operandNext(after);
}

const ALNUM_CHAR = /^[\p{L}\p{N}]$/u;
const DECIMAL = /^\p{Nd}+$/u;

/** `word` without the punctuation at its edges ("z," is "z"), by code point. */
function core(word: string): string[] {
  const chars = [...word];
  let start = 0;
  let end = chars.length;
  while (start < end && !ALNUM_CHAR.test(chars[start])) start += 1;
  while (end > start && !ALNUM_CHAR.test(chars[end - 1])) end -= 1;
  return chars.slice(start, end);
}

/** A lone letter or digit, or a number: what a power's operand is. */
function operand(word: string): boolean {
  const chars = core(word);
  return DECIMAL.test(chars.join("")) || chars.length === 1;
}

/** A body spaced inside both markers that starts or ends on a lone letter or digit is two
 * powers' insides ("x ** y and z ** w" pairs "** y and z **", "x ** y ** z, so" pairs
 * "** z, so **"), never one bold. An emoji is no operand ("** 🔥 hot deal **" is bold). */
function operandEdge(body: string): boolean {
  const words = body.trim().split(/\s+/);
  return operand(words[0]) || operand(words[words.length - 1]);
}

/** The closer is followed by an operand ("** 2", "** x", "** (n + 1)"). */
function operandNext(after: string): boolean {
  const word = after.trim().split(/\s+/)[0] ?? "";
  return word !== "" && (word.startsWith("(") || operand(word));
}

/**
 * The closed bold at `index` with the spaces inside its markers gone, and where it ends:
 * CommonMark draws no bold that opens or closes on a space, so "** nighttime zoomies**"
 * showed its stars (2026-12-13). A power written out ("2 ** 3 ** 2", "x ** y ** z",
 * "base ** exp ** 2") is no bold at all: null, and its stars are read as characters, so a
 * bold after it on the line ("x ** y ** z, so **brackets** help") still pairs. The server's
 * twin is `_tidy_bold` in apps/api/app/modules/chat/inline_boundaries.py.
 */
function tidyBold(text: string, index: number, end: number): [string, number] | null {
  const marker = text.startsWith("***", index) ? "***" : "**";
  let inner = text.slice(index + marker.length, end - marker.length);
  const lead = inner.replace(/^[ \t]+/, "");
  const closer = QUOTE_CLOSERS[lead.slice(0, 1)] ?? "";
  const quoted =
    closer !== "" &&
    (lead[1] === " " || lead[1] === "\t") &&
    text[end] === closer &&
    !lead.slice(1).includes(closer);
  let stop = end;
  if (quoted) {
    inner = lead.slice(1);
    stop = end + 1;
  }
  if (!quoted && aPower(inner, text.slice(end))) return null;
  const body = inner.replace(/^[ \t]+|[ \t]+$/g, "");
  if (!(quoted ? wordInside(body) : paddedBold(inner, text.slice(end)))) {
    return [text.slice(index, stop), stop];
  }
  if (quoted) return [`${lead[0]}${marker}${body}${marker}${closer}`, stop];
  return [`${marker}${body}${marker}`, stop];
}

function readEmphasis(text: string, index: number): number | null {
  if (text[index] !== "*" || text.startsWith("**", index)) return null;
  if (text[index + 1] === " ") return null;
  const close = text.indexOf("*", index + 1);
  if (close < 0 || text.startsWith("**", close)) return null;
  const inner = text.slice(index + 1, close);
  if (!inner || inner.includes("\n")) return null;
  if (![...inner].some((char) => LETTER.test(char) && !isCjk(char))) return null;
  return close + 1;
}

// One letter in bold or italics, inside a word: a mnemonic's "**A**ffect is
// **A**ction" became "**A** ffect is **A** ction" (2026-10-29). Letters of an alphabet
// (Latin, Greek, Cyrillic): in a syllabary such as Amharic's, one sign is a syllable. A
// longer span ("the**US**economy"), or one against a digit ("**at**40"), is still a missing space. The
// server's twin is apps/api/app/modules/chat/inline_boundaries.py.
const ALPHABET = "A-Za-z\u00c0-\u024f\u0370-\u03ff\u0400-\u04ff";
const IN_WORD = new RegExp(`^(\\*{1,3})[${ALPHABET}]\\1$`);
const ALPHABET_LETTER = new RegExp(`^[${ALPHABET}]$`);

function inWord(span: string, neighbour: string): boolean {
  return ALPHABET_LETTER.test(neighbour) && IN_WORD.test(span);
}

// A word's head in bold or italics, a mnemonic's syllable: "**He**ard **Li**ttle" stays as
// written (the server's _word_head, maya#106). One capital and one small letter at a word's
// start, the rest of the word in small letters after it, on a line with two such heads or more.
const WORD_HEAD = /^(\*{1,3})[A-Z\u00c0-\u00de][a-z\u00df-\u00ff]\1$/;
const SMALL_LETTER = /^[a-z\u00df-\u00ff]$/;
const HEADS_IN_LINE = /(\*{1,3})[A-Z\u00c0-\u00de][a-z\u00df-\u00ff]\1(?=[a-z\u00df-\u00ff])/g;

function isMnemonic(line: string): boolean {
  return (line.match(HEADS_IN_LINE) ?? []).length >= 2;
}

function wordHead(span: string, previous: string, next: string, mnemonic: boolean): boolean {
  return (
    mnemonic && WORD_HEAD.test(span) && !ALPHABET_LETTER.test(previous) && SMALL_LETTER.test(next)
  );
}

function emit(out: string[], span: string, next: string, mnemonic = false): void {
  const previous = out.length > 0 ? lastChar(out[out.length - 1]) : "";
  if (out.length > 0 && glueBefore(previous) && !inWord(span, previous)) out.push(" ");
  out.push(span);
  const after = charAt(next, 0);
  if (glueAfter(after) && !inWord(span, after) && !wordHead(span, previous, after, mnemonic)) out.push(" ");
}

function repairLine(line: string): string {
  const mnemonic = isMnemonic(line);
  const out: string[] = [];
  let index = 0;
  while (index < line.length) {
    if (line[index] === "\\") {
      const end = skipCommand(line, index);
      out.push(line.slice(index, end));
      index = end;
      continue;
    }
    // A URL or a ($$) price tier is copied as written.
    const verbatimEnd = readUrl(line, index) ?? readPriceTier(line, index);
    if (verbatimEnd != null) {
      out.push(line.slice(index, verbatimEnd));
      index = verbatimEnd;
      continue;
    }
    const readers = [readInlineCodeSpan, readMath, readLink, readBold, readEmphasis];
    let matched = false;
    for (const reader of readers) {
      const found = reader(line, index);
      if (found == null) continue;
      const tidied: [string, number] | null =
        reader === readBold ? tidyBold(line, index, found) : [line.slice(index, found), found];
      if (tidied == null) continue;
      const [span, end] = tidied;
      emit(out, span, line.slice(end, end + 2), mnemonic);
      index = end;
      matched = true;
      break;
    }
    if (matched) continue;
    if (line[index] === "*") {
      let cursor = index;
      while (cursor < line.length && line[cursor] === "*") cursor += 1;
      if (cursor - index >= 3 || cursor === line.length || /\s/.test(line[cursor] ?? "")) {
        out.push(line.slice(index, cursor));
        index = cursor;
        continue;
      }
    }
    const char = charAt(line, index);
    out.push(char);
    index += char.length;
  }
  return out.join("");
}

function repairProse(prose: string): string {
  return prose
    .split("\n")
    .map((line) => (leaveProseLine(line) ? line : repairLine(line)))
    .join("\n");
}

export function repairInlineTokenBoundaries(text: string): string {
  return applyOutsideFences(text, repairProse);
}
