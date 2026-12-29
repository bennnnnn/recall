import { findDraftNodes, type DraftNode } from "@/lib/math/keyboard/draftNodes";
import { draftShowsMathPreview } from "@/lib/math/keyboard/draftText";
import { mathDelimiters } from "@/lib/math/keyboard/formulaMarks";
import type { TextSelection } from "@/lib/math/keyboard/symbols";

type Edit = { text: string; selection: TextSelection };
type Rows = Extract<DraftNode, { kind: "cases" }>;

const caretAt = (text: string, at: number): Edit => ({ text, selection: { start: at, end: at } });

/** The stack of equations the caret is in, or the draft's last. */
function rowsAt(text: string, caret: number): Rows | undefined {
  const stacks = findDraftNodes(text).filter((node): node is Rows => node.kind === "cases");
  return stacks.find((node) => caret >= node.start && caret <= node.end) ?? stacks.at(-1);
}

/** The formula the caret is in, without its `$`; a draft of maths typed with none is one whole. */
function formulaAt(text: string, caret: number): { from: number; to: number } | null {
  const marks = mathDelimiters(text);
  if (marks.length === 0) return !text.includes("$") && draftShowsMathPreview(text) ? { from: 0, to: text.length } : null;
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
  const stack = rowsAt(text, caret);
  if (stack) {
    const at = Math.max(0, stack.rows.findLastIndex((row) => caret > row.open));
    const [row, next] = [stack.rows[at]!, stack.rows[at + 1]];
    if (next && next.close === next.open + 1) return caretAt(text, next.close);
    if (!text.slice(row.open + 1, row.close).trim()) return null;
    return caretAt(`${text.slice(0, row.close + 1)}\\\\{}${text.slice(row.close + 1)}`, row.close + 4);
  }
  const formula = formulaAt(text, caret);
  const line = formula && text.slice(formula.from, formula.to).trim();
  if (!line) return null;
  const first = `\\begin{cases}{${line}}\\\\{`;
  const [open, close] = text.includes("$") || text.includes("\\(") ? ["", ""] : ["$", "$"];
  const head = text.slice(0, formula.from) + open + first;
  const stacked = `${head}}\\end{cases}${close}${text.slice(formula.to)}`;
  // Half a command typed on the phone's keyboard (`x^{2`) would close no box.
  return rowsAt(stacked, head.length) ? caretAt(stacked, head.length) : null;
}
