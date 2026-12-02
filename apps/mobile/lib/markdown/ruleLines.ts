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
 * Two or more dashes alone on a line (up to three spaces before them): a rule or a heading's
 * underline. One dash is left alone: while a reply streams it is a list item's start.
 */
const DASH_LINE = /^ {0,3}-{2,}[ \t]*$/;

export function dashesAreRules(content: string): string {
  if (!content.includes("-")) return content;
  const lines = content.split("\n");
  const fenced = fencedLines(content);
  const out: string[] = [];
  for (const [index, line] of lines.entries()) {
    const before = index > 0 ? lines[index - 1]! : "";
    if (!fenced[index] && !fenced[index - 1] && DASH_LINE.test(line) && before.trim()) {
      out.push("");
    }
    out.push(line);
  }
  return out.join("\n");
}
