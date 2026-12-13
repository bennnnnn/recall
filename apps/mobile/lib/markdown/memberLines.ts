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

// An item whose line is a bold title alone ("1. 🧠 **Do a focused review**"): the unmarked line
// just under it says what the title means, so it stays a line of text under the title (a hard
// break ends the title, the owner's layout of 2026-12-12), never a member.
// Its emoji slot takes emoji only, as the server's Unicode-aware class does (review of #3038).
const TITLE_ONLY = new RegExp(
  String.raw`^[ \t]*(?:[0-9]{1,3}[.)]|[-*+])[ \t]+(?:(?:\uD83C[\uDDE6-\uDDFF\uDF00-\uDFFF]|\uD83D[\uDC00-\uDFFF]|\uD83E[\uDC00-\uDEFF]|[\u00A9\u00AE\u203C\u2049\u2122\u2139\u2190-\u21FF\u2300-\u23FF\u25A0-\u25FF\u2600-\u27BF\u2B00-\u2BFF\u2014\uFE0F\u200D])+[ \t]+)?\*\*[^*\n]+\*\*:?[ \t]*\\?$`,
);
const SENTENCE_END = /[.!?:]\s*$/;

// `content`: the column where the item's own text starts ("1. " puts it at 3).
type Item = { indent: string; mark: string; line: string; content: number };

function width(indent: string): number {
  return indent.replace(/\t/g, "    ").length;
}

function memberIndent(item: Item): string {
  return " ".repeat(width(item.indent) + (/^\d/.test(item.mark) ? 4 : 2));
}

function hardBreak(line: string): boolean {
  return line.endsWith("  ") || line.endsWith("\\");
}

/** `line`'s text when it is unmarked and indented within `owner`'s item. */
function plainLine(line: string, owner: Item): string | null {
  const indented = INDENTED.exec(line);
  // A formula under the title is a member, as before.
  if (indented == null || NOT_A_MEMBER.test(indented[2]!) || indented[2]!.startsWith("$")) return null;
  // A fence ends the description: its lines are its own.
  if (/^(?:`{3,}|~{3,})/.test(indented[2]!)) return null;
  const indent = width(indented[1]!);
  return indent > width(owner.indent) && indent < owner.content + 4 ? indented[2]! : null;
}

/**
 * How many lines from `index`, just under `owner`'s bold title alone, are the title's
 * description: unmarked, up to the first that ends a sentence. One line is one when it is a
 * sentence (four words or a closing mark); several, when they end one. 0 when none.
 */
function description(lines: string[], index: number, owner: Item | null): number {
  const above = index > 0 ? lines[index - 1]! : "";
  if (owner == null || above !== owner.line || !TITLE_ONLY.test(above)) return 0;
  const texts: string[] = [];
  for (const line of lines.slice(index)) {
    const text = plainLine(line, owner);
    // A line goes on with the description only when it continues its sentence (lower case).
    if (text == null || (texts.length > 0 && !/^\p{Ll}/u.test(text))) break;
    texts.push(text);
    if (SENTENCE_END.test(text)) break;
  }
  if (texts.length === 0) return 0;
  // Another unmarked point right after it: the lines are a list with no marks, members all.
  const after = index + texts.length;
  if (after < lines.length && plainLine(lines[after]!, owner) != null) return 0;
  const ended = SENTENCE_END.test(texts[texts.length - 1]!);
  // Words as Python's split() counts them: a trailing space adds none.
  if (texts.length === 1) return ended || texts[0]!.trim().split(/\s+/).length >= 4 ? 1 : 0;
  return ended ? texts.length : 0;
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
  // The item's line stops mid-sentence, or the line just above ends on a comma: this line goes
  // on with it.
  const stopsMid = MID_SENTENCE.test(owner.line.trimEnd()) || above.trimEnd().endsWith(",");
  if (stopsMid && !indented[2]!.startsWith("$")) return null;
  const indent = width(indented[1]!);
  // Four or more past the item's content column is code, as CommonMark reads it.
  if (indent <= width(owner.indent) || indent >= owner.content + 4) return null;
  return `${memberIndent(owner)}- ${indented[2]!}`;
}

function formulaBlock(lines: string[], start: number, display: boolean[]): number {
  let end = start;
  while (end < lines.length && lines[end]!.trim() && CODE_INDENT.test(lines[end]!)) {
    if (display[end] || !typeset(lines[end]!)) return start;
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
    const described = display[index] ? 0 : description(lines, index, owner);
    if (described > 0) {
      // Once: a presented reply's title already ends in its break.
      out[out.length - 1] = `${out[out.length - 1]!.trimEnd().replace(/\\$/, "")}\\`;
      out.push(...lines.slice(index, index + described));
      index += described;
      continue;
    }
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
    if (item != null) {
      owner = { indent: item[1]!, mark: item[2]!, line, content: width(item[0].slice(0, -1)) };
    }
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
