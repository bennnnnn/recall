import { isUprightMathWord } from "@/lib/math/glyphs";
import { findDraftNodes, type DraftNode } from "@/lib/math/keyboard/draftNodes";
import { draftShowsMathPreview } from "@/lib/math/keyboard/draftText";
import { mathDelimiters } from "@/lib/math/keyboard/formulaMarks";
import type { TextSelection } from "@/lib/math/keyboard/symbols";

type Edit = { text: string; selection: TextSelection };
type Rows = Extract<DraftNode, { kind: "cases" }>;

const caretAt = (text: string, at: number): Edit => ({ text, selection: { start: at, end: at } });

/** The stack of equations the caret is in, or the last of its own formula. */
function rowsAt(text: string, caret: number, { from, to }: { from: number; to: number }): Rows | undefined {
  const stacks = findDraftNodes(text).filter((node): node is Rows => node.kind === "cases" && node.start >= from && node.end <= to);
  return stacks.find((node) => caret >= node.start && caret <= node.end) ?? stacks.at(-1);
}

/** A typed word standing alone. Letters beside an operation are a product (`xyz = 5`, `2 + ab`); "Solve -x=3" opens on a sign, not one. */
const TYPED_WORD = /(?<=^|\s)(?<![=+\-*/^<>]\s*)[A-Za-z]{2,}(?!\s*(?:[=+*/^<>]|-\s))[,.:;?!]*(?=\s|$)/g;

/** The maths the caret is in, in a draft typed with no `$`: between the words around it ("Solve x+y=5"). */
function typedMathAt(text: string, caret: number): { from: number; to: number } | null {
  let from = 0;
  for (const word of text.matchAll(TYPED_WORD)) {
    if (isUprightMathWord(word[0])) continue;
    if (caret <= word.index) return { from, to: word.index };
    from = word.index + word[0].length;
    if (caret < from) return null;
  }
  return { from, to: text.length };
}

/** The formula the caret is in, without its `$`. */
function formulaAt(text: string, caret: number): { from: number; to: number } | null {
  const marks = mathDelimiters(text);
  if (marks.length === 0) return !text.includes("$") && draftShowsMathPreview(text) ? typedMathAt(text, caret) : null;
  for (let i = 0; i + 1 < marks.length; i += 2) {
    if (caret >= marks[i]!.end && caret <= marks[i + 1]!.start) return { from: marks[i]!.end, to: marks[i + 1]!.start };
  }
  return null;
}

/**
 * The ↵ key: an empty line under the caret's own, its caret in it. The first one stacks the
 * formula as equations written together (`\begin{cases}{x+y=5}\\{}\end{cases}`). Null where a
 * line is empty already or the draft holds no maths: nothing moves.
 */
export function spliceMathNewLine(text: string, caret: number): Edit | null {
  const formula = formulaAt(text, caret);
  if (!formula) return null;
  const stack = rowsAt(text, caret, formula);
  if (stack) {
    const at = Math.max(0, stack.rows.findLastIndex((row) => caret > row.open));
    const [row, next] = [stack.rows[at]!, stack.rows[at + 1]];
    if (next && next.close === next.open + 1) return caretAt(text, next.close);
    if (!text.slice(row.open + 1, row.close).trim()) return null;
    return caretAt(`${text.slice(0, row.close + 1)}\\\\{}${text.slice(row.close + 1)}`, row.close + 4);
  }
  const whole = text.slice(formula.from, formula.to);
  const line = whole.trim();
  if (!line) return null;
  const from = formula.from + whole.indexOf(line);
  const first = `\\begin{cases}{${line}}\\\\{`;
  const [open, close] = text.includes("$") || text.includes("\\(") ? ["", ""] : ["$", "$"];
  const head = text.slice(0, from) + open + first;
  const stacked = `${head}}\\end{cases}${close}${text.slice(from + line.length)}`;
  // Half a command typed on the phone's keyboard (`x^{2`) would close no box.
  return rowsAt(stacked, head.length, { from: 0, to: stacked.length }) ? caretAt(stacked, head.length) : null;
}

/** The draft as it is sent: a line opened with ↵ and left empty at the end goes, and one line left is a formula again. */
export function withoutEmptyLastLines(text: string): string {
  let sent = text;
  for (const node of findDraftNodes(text).reverse()) {
    if (node.kind !== "cases") continue;
    const filled = node.rows.findLastIndex((row) => text.slice(row.open + 1, row.close).trim());
    if (filled < 0 || filled === node.rows.length - 1) continue;
    const [first, last, end] = [node.rows[0]!, node.rows[filled]!, node.rows.at(-1)!];
    sent = filled === 0
      ? sent.slice(0, node.start) + text.slice(first.open + 1, first.close) + sent.slice(node.end)
      : sent.slice(0, last.close + 1) + sent.slice(end.close + 1);
  }
  return sent;
}
