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

import { closesFence, readFenceMarker, type OpenFence } from "@/lib/fence/scan";
import { displayMathLines, rewriteFenced } from "@/lib/markdown/markdownRegions";

const ITEM = /^([ \t]*)([0-9]{1,3}[.)]|[-*+])[ \t]+\S/;
const MARGIN_BULLET = /^[-*+][ \t]+\S/;
const INDENTED = /^( {2,}|\t+)(\S.*)$/;
const NOT_A_MEMBER = /^(?:[0-9]{1,3}[.)][ \t]|[-*+][ \t]|\||>|\$\$|\\\[)/;
// Inline maths with a TeX command inside dollars: PHP's "$user_id" or "$HOME" has none.
const MATH_SPAN = /\$([^$\n]*)\$/g;
const TEX_COMMAND = /\\[A-Za-z]/;

/** A maths span on `line` holds a TeX command (spans read once each: linear). */
function typeset(line: string): boolean {
  for (const span of line.matchAll(MATH_SPAN)) if (TEX_COMMAND.test(span[1]!)) return true;
  return false;
}
const CODE_INDENT = /^(?: {4,}|\t)/;
// An item whose own line stops mid-sentence, on a word or a comma: the indented lines under
// it go on with the sentence, so only a formula among them is a member.
const MID_SENTENCE = /(?:[\p{L}\p{N}]|,)$/u;

type Item = { indent: string; mark: string; line: string };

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
  if (MID_SENTENCE.test(owner.line.trimEnd()) && !indented[2]!.startsWith("$")) return null;
  const depth = width(indented[1]!) - width(owner.indent);
  // Four or more past the member column is code ("1. Run this:" then "        npm install").
  if (depth <= 0 || depth >= memberIndent(owner).length - width(owner.indent) + 4) return null;
  return `${memberIndent(owner)}- ${indented[2]!}`;
}

/** The end of the indented block at `start` when every line holds typeset maths. The text's
 * last line counts when a line above it in the block does: while streaming it is the line still
 * being written, and the block must not flip back to code until its dollar closes. */
function formulaBlock(lines: string[], start: number, display: boolean[]): number {
  let end = start;
  while (end < lines.length && lines[end]!.trim() && CODE_INDENT.test(lines[end]!)) {
    const last = end === lines.length - 1 && end > start;
    if (display[end] || !(typeset(lines[end]!) || last)) return start;
    end += 1;
  }
  return end;
}

function nest(prose: string): string {
  const lines = prose.split("\n");
  const display = displayMathLines(lines);
  const out: string[] = [];
  let owner: Item | null = null;
  // The text's start counts: a streaming tail starts at the block, its paragraph above it.
  let underParagraph = true;
  // A fence indented under a list item ("    ```bash"): its lines are its own.
  let inner: OpenFence | null = null;
  let index = 0;
  while (index < lines.length) {
    const line = lines[index]!;
    const marker = readFenceMarker(line.replace(/^[ \t]+/, ""));
    if (inner != null || (marker != null && !marker.info.includes("|"))) {
      if (inner == null) inner = { char: marker!.char, len: marker!.len };
      else if (marker != null && closesFence(marker, inner)) inner = null;
      out.push(line);
      index += 1;
      continue;
    }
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
      for (const row of lines.slice(index, end)) out.push(`- ${row.trimStart()}`);
      index = end;
      underParagraph = false;
      continue;
    }
    const item = ITEM.exec(line);
    if (item != null) owner = { indent: item[1]!, mark: item[2]!, line };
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
