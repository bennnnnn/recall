/**
 * A line of dashes under a line of text is a rule, never that line's heading.
 *
 * In Markdown, `---` straight under a text line underlines it as a heading (a setext
 * heading): "I₁ = 12 V / 4 Ω = 3 A" then `---` drew the working as one large heading, while
 * the shared page (`modules/sharing/page_markdown.py`) draws the same text with a rule under
 * it (QA walk, 2026-12-02). A blank line before the dashes makes them the rule both draw.
 * Only dashes; fenced code is left as it is.
 */
import { fencedLines } from "@/lib/fence/scan";

/**
 * Three or more dashes alone on a line (up to three spaces before them): a rule, or a heading's
 * underline under text. Fewer are no rule on either side, and while a reply streams one dash
 * is a list item's start: they are left alone.
 */
const DASH_LINE = /^ {0,3}-{3,}[ \t]*$/;

/** Whether `line`, under `above`, is dashes that would underline it as a heading. */
export function isRuleUnderText(above: string, line: string): boolean {
  return Boolean(above.trim()) && DASH_LINE.test(line);
}

export function dashesAreRules(content: string): string {
  if (!content.includes("-")) return content;
  const lines = content.split("\n");
  const fenced = fencedLines(content);
  const out: string[] = [];
  for (const [index, line] of lines.entries()) {
    const before = index > 0 ? lines[index - 1]! : "";
    if (!fenced[index] && !fenced[index - 1] && isRuleUnderText(before, line)) out.push("");
    out.push(line);
  }
  return out.join("\n");
}
