/**
 * A list item's members, written without their marks or at the margin, nested under it.
 *
 * The scan layout nests each item's members four spaces in, as a list. Three ways a model
 * missed it (590-turn live test, 2026-12-03): members at the margin ("1. **Strong grades**…"
 * then "- Chemistry matters…") read as a second list (maya#36); members indented with no
 * mark joined the item's own line (leo#38); formulas indented four spaces under a paragraph
 * became a code block showing LaTeX (leo#36). The first two become nested members of the
 * item just above them, with no blank line between (a run of lines kept apart by hard
 * breaks, as calculation rows are, stays); the third becomes a list when every line of the
 * block holds typeset maths. Twin: apps/api/app/modules/chat/member_lines.py, both held to
 * docs/fixtures/presentation_cases.json.
 */

import { displayMathLines, rewriteFenced } from "@/lib/markdown/markdownRegions";

const ITEM = /^([ \t]*)(\d{1,3}[.)]|[-*+])[ \t]+\S/;
const MARGIN_BULLET = /^[-*+][ \t]+\S/;
const INDENTED = /^( {2,}|\t+)(\S.*)$/;
const NOT_A_MEMBER = /^(?:\d{1,3}[.)][ \t]|[-*+][ \t]|`{3}|~{3}|\||>|\$\$|\\\[)/;
const TYPESET_MATHS = /\$[^$\n]*[\\^_][^$\n]*\$/;
const CODE_INDENT = /^(?: {4,}|\t)/;

type Item = { indent: string; mark: string };

function width(indent: string): number {
  return indent.replace(/\t/g, "    ").length;
}

function memberIndent(item: Item): string {
  return " ".repeat(width(item.indent) + (/^\d/.test(item.mark) ? 4 : 2));
}

function hardBreak(line: string): boolean {
  return line.endsWith("  ") || line.endsWith("\\");
}

function member(line: string, above: string, owner: Item | null): string | null {
  if (owner == null) return null;
  if (MARGIN_BULLET.test(line)) {
    const numberedAtMargin = /^\d/.test(owner.mark) && owner.indent === "";
    return numberedAtMargin ? memberIndent(owner) + line : null;
  }
  const indented = INDENTED.exec(line);
  if (indented == null || NOT_A_MEMBER.test(indented[2]!)) return null;
  if (hardBreak(line) || hardBreak(above)) return null;
  if (width(indented[1]!) <= width(owner.indent)) return null;
  return `${memberIndent(owner)}- ${indented[2]!}`;
}

function formulaBlock(lines: string[], start: number, display: boolean[]): number {
  let end = start;
  while (end < lines.length && lines[end]!.trim() && CODE_INDENT.test(lines[end]!)) {
    if (display[end] || !TYPESET_MATHS.test(lines[end]!)) return start;
    end += 1;
  }
  return end;
}

function nest(prose: string): string {
  const lines = prose.split("\n");
  const display = displayMathLines(lines);
  const out: string[] = [];
  let owner: Item | null = null;
  let underParagraph = false;
  let index = 0;
  while (index < lines.length) {
    const line = lines[index]!;
    if (!line.trim()) {
      underParagraph = owner == null && out.length > 0 && out[out.length - 1]!.trim() !== "";
      owner = null;
      out.push(line);
      index += 1;
      continue;
    }
    const above = index > 0 ? lines[index - 1]! : "";
    const nested = display[index] ? null : member(line, above, owner);
    if (nested != null) {
      out.push(nested);
      index += 1;
      continue;
    }
    const end = underParagraph ? formulaBlock(lines, index, display) : index;
    if (end > index) {
      for (const row of lines.slice(index, end)) out.push(`- ${row.trim()}`);
      index = end;
      underParagraph = false;
      continue;
    }
    const item = ITEM.exec(line);
    if (item != null) owner = { indent: item[1]!, mark: item[2]! };
    else if (!line.startsWith(" ") && !line.startsWith("\t")) owner = null;
    underParagraph = false;
    out.push(line);
    index += 1;
  }
  return out.join("\n");
}

/** `text` with each list item's unmarked or margin members nested under it, and a block of
 * indented formulas under a paragraph made a list. */
export function nestMemberLines(text: string): string {
  if (!text || !text.includes("\n")) return text;
  return rewriteFenced(text, nest, () => null);
}
