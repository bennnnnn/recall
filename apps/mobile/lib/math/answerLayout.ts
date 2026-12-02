import { splitInlineMath } from "@/lib/markdown/inlineMath";
import { stripEmbeddedDollarWraps, stripRedundantDollarWrap } from "@/lib/math/fenceRetag";
import { proseWordCount } from "@/lib/math/proseWords";
import { rewriteSolutionSeparatorBars } from "@/lib/math/solutionBars";
import { spokenFormula } from "@/lib/math/spokenFormula";
import { stripTrailingFenceCloser } from "@/lib/fence/openTail";

/** Break only independent equation alternatives; each separator stays with
 * its following branch and trailing parameter conditions remain untouched. */
export function splitAnswerBranches(text: string): string[] {
  if (/\\(?:begin|left|right)\b/.test(text)) return [text];
  const separators: { start: number; end: number }[] = [];
  const equations: number[] = [];
  let braces = 0;
  let parens = 0;
  let brackets = 0;
  for (let i = 0; i < text.length; i += 1) {
    if (braces === 0 && parens === 0 && brackets === 0) {
      const separator = text[i] === "\\"
        ? text.slice(i).match(/^\\text\{\s*or\s*\}/)?.[0]
        : text.startsWith("or", i) && /\s/.test(text[i - 1] ?? "") && /\s/.test(text[i + 2] ?? "")
          ? "or"
          : null;
      if (separator) {
        separators.push({ start: i, end: i + separator.length });
        i += separator.length - 1;
        continue;
      }
      if (text[i] === "=") equations.push(i);
    }
    if (text[i] === "\\" && /[\\{}()[\]]/.test(text[i + 1] ?? "")) {
      // Escaped structural delimiters are not safe line-break boundaries.
      return [text];
    }
    if (text[i] === "{") braces += 1;
    else if (text[i] === "}") braces -= 1;
    else if (text[i] === "(") parens += 1;
    else if (text[i] === ")") parens -= 1;
    else if (text[i] === "[") brackets += 1;
    else if (text[i] === "]") brackets -= 1;
    if (braces < 0 || parens < 0 || brackets < 0) return [text];
  }
  if (!separators.length || braces || parens || brackets) return [text];
  const starts = [0, ...separators.map((separator) => separator.end)];
  const ends = [...separators.map((separator) => separator.start), text.length];
  if (!starts.every((start, i) => equations.some((at) => at >= start && at < ends[i]))) return [text];
  const cuts = [0, ...separators.map((separator) => separator.start), text.length];
  return cuts.slice(0, -1).map((start, i) => text.slice(start, cuts[i + 1]).trim());
}

/**
 * An answer written as a sentence around its formulas ("$a = g\sin\theta$, which at
 * $30^\circ$ gives …"): two or more words outside the maths, or a note in brackets after
 * the value (`endsInNote`), and no LaTeX there.
 * Its formulas keep their dollars, so the words are drawn as words.
 */
export function answerReadsAsProse(text: string): boolean {
  const parts = splitInlineMath(text);
  if (!parts.some((part) => part.type === "math")) return false;
  const prose = parts.filter((part) => part.type === "text").map((part) => part.value);
  if (prose.some((value) => /\\[A-Za-z]/.test(value))) return false;
  return endsInNote(parts) || prose.reduce((words, value) => words + proseWordCount(value), 0) >= 2;
}

/**
 * A value and its meaning after it in brackets, as a worked answer writes one ("$x = 3.74$
 * (to 3 s.f.)", "$0$ (at x=1)"): the note is words. With the dollars dropped it was set as
 * maths, "0(at x=1)" in italic letters (2026-11-13).
 */
function endsInNote(parts: ReturnType<typeof splitInlineMath>): boolean {
  const last = parts.at(-1);
  return parts.length > 1 && last?.type === "text" && /^\s*\([^()]*[A-Za-z]{2}[^()]*\)[.\s]*$/.test(last.value);
}

/**
 * What an answer card's value says, the same for its screen-reader label and for read-aloud:
 * a formula as words, or a sentence with each of its formulas read out ("It moves 4 m.").
 * A chemistry value is text and is read as written by its callers.
 */
export function spokenAnswerValue(raw: string): string {
  const text = normalizeAnswerContent(raw);
  const parts = splitInlineMath(text);
  if (!parts.some((part) => part.type === "math")) return spokenFormula(text);
  return parts.map((part) => (part.type === "math" ? spokenFormula(part.value) : part.value)).join("");
}

/**
 * An answer card's value as it is drawn: `\boxed{…}` opened, the dollars a model wrapped
 * around it dropped; a sentence keeps its dollars, so its words stay words.
 */
export function normalizeAnswerContent(raw: string): string {
  const text = stripTrailingFenceCloser(raw.trim());
  const boxed = text.match(/^\\boxed\{([\s\S]+)\}$/);
  if (boxed) return rewriteSolutionSeparatorBars(boxed[1].trim());
  // Unwrapped, a sentence's words would be typeset as italic variables.
  if (answerReadsAsProse(text)) return text;
  return rewriteSolutionSeparatorBars(
    stripEmbeddedDollarWraps(stripRedundantDollarWrap(text)),
  );
}
