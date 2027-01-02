/**
 * Turn a follow-up question into text MathText can typeset.
 * The server sends chips as plain text, their maths as characters (x², v₀;
 * `related.latex.chip_text`): `$…$` reaches the phone only in a chip cached
 * before that, and a bare `X^2 = 9` still gets dollars so the caret is a
 * superscript. Already-delimited spans are left alone; a sum of money is no span.
 */

import { markdownToSpeechText } from "@/lib/markdown/plain";
import { repairLeakedMath } from "@/lib/math/healMathSource";
import { readGroup } from "@/lib/math/latexGroups";
import { readInlineMathSpan } from "@/lib/markdown/inlineMath";

const MATH_ISLAND =
  /[A-Za-z](?:\s*[\^_]\s*(?:\{[^{}\n]+\}|\d+))+(?:\s*[-+*/=]\s*(?:[A-Za-z]|\d+(?:\.\d+)?))*/g;

const GLUED_RADICAL = /\^\s*\d+\s*\\sqrt/;
const GLUED_VARIABLE = /(?<![A-Za-z\\^_{])[A-Za-z]\d+/;
const MIN_WORDS = 4;
/** A power or a maths sign: the line holds a problem ("Solve x² = x + 1"). */
const HOLDS_MATHS = /[²³⁴⁵⁶⁷⁸⁹=+−×÷√∫^]/;

function prevSignificant(text: string): string {
  const stripped = text.trimEnd();
  return stripped.length > 0 ? stripped[stripped.length - 1]! : "";
}

/** Spaces around = and a binary + or -. A power group is left as written. */
function spaceMathSpan(span: string): string {
  let out = "";
  let i = 0;
  while (i < span.length) {
    const ch = span[i]!;
    if (ch === "\\") {
      let j = i + 1;
      while (j < span.length && /[A-Za-z]/.test(span[j]!)) j += 1;
      out += span.slice(i, j);
      i = j;
      continue;
    }
    if (ch === "^" || ch === "_") {
      if (span[i + 1] === "{") {
        const j = readGroup(span, i + 1)?.next ?? span.length;
        out += span.slice(i, j);
        i = j;
        continue;
      }
      out += ch;
      i += 1;
      continue;
    }
    const prev = prevSignificant(out);
    const binary =
      ch === "=" ||
      ((ch === "+" || ch === "-") && prev !== "" && !"+=-*/(^".includes(prev));
    if (binary) {
      if (out.length > 0 && !out.endsWith(" ")) out += " ";
      out += `${ch} `;
      i += 1;
      while (span[i] === " ") i += 1;
      continue;
    }
    out += ch;
    i += 1;
  }
  return out.trim();
}

/**
 * Each `$…$` span of `text` mapped by `fn`, paired as the renderer pairs them
 * (`readInlineMathSpan`): in "$150 instead of $100" both dollars are money, where a
 * plain pairing read "150 instead of " as maths and closed it up ("of$100", round 2).
 */
function mapDelimitedMath(text: string, fn: (span: string) => string): string {
  let out = "";
  let i = 0;
  while (i < text.length) {
    const span = text[i] === "$" ? readInlineMathSpan(text, i) : null;
    if (span) {
      out += `$${fn(span.value)}$`;
      i = span.end;
      continue;
    }
    out += text[i];
    i += 1;
  }
  return out;
}

function mathStaysApart(text: string): boolean {
  let apart = true;
  mapDelimitedMath(text, (span) => {
    if (GLUED_RADICAL.test(span) || GLUED_VARIABLE.test(span)) apart = false;
    return span;
  });
  return apart;
}

/**
 * The line to send when a similar question is tapped: a question, a problem to solve ("Solve
 * x² = x + 1") or a topic ("Effective ways of reading"), so it need not end in a question mark.
 * A fragment, or a number glued to a letter or a radical, is none of them.
 * A tight `$x=5$` is spaced so the letter and the number stay apart.
 */
export function suggestionToSend(text: string): string | null {
  const cleaned = text.replace(/\s+/g, " ").trim();
  // Letters in any script, with the marks written on them: Hindi's vowel signs cut its words up.
  const words = cleaned.match(/\p{L}[\p{L}\p{M}]+/gu)?.length ?? 0;
  // A problem is named in few words ("Solve x² = x + 1", "Is 91 prime?"), "Why 3?" in too few.
  const needed = HOLDS_MATHS.test(cleaned) ? 1 : /\d/.test(cleaned) ? 2 : MIN_WORDS;
  if (words < needed) return null;
  if (!mathStaysApart(cleaned)) return null;
  return mapDelimitedMath(mapDelimitedMath(cleaned, repairLeakedMath), spaceMathSpan);
}

export function wrapSuggestionMath(text: string): string {
  let out = "";
  let i = 0;
  while (i < text.length) {
    const span = text[i] === "$" ? readInlineMathSpan(text, i) : null;
    if (span) {
      out += text.slice(i, span.end);
      i = span.end;
      continue;
    }
    MATH_ISLAND.lastIndex = i;
    const match = MATH_ISLAND.exec(text);
    if (!match) {
      out += text.slice(i);
      break;
    }
    const dollar = text.indexOf("$", i);
    if (dollar !== -1 && dollar < match.index) {
      // A span may open there; a dollar that opens none is money, read as a word.
      const next = readInlineMathSpan(text, dollar) ? dollar : dollar + 1;
      out += text.slice(i, next);
      i = next;
      continue;
    }
    out += text.slice(i, match.index);
    out += `$${match[0]}$`;
    i = match.index + match[0].length;
  }
  return out;
}

/**
 * What a screen reader says for a follow-up: the line as it is drawn, its maths in words
 * ("What if v sub f equals 36 km/h?"), never the LaTeX source the row is typeset from.
 */
export function spokenPrompt(prompt: string): string {
  return markdownToSpeechText(wrapSuggestionMath(prompt)) || prompt;
}
