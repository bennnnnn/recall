/**
 * A user's message keeps the line breaks they typed.
 *
 * The bubble renders Markdown, where a single newline is a soft break that joins two
 * lines with a space: "Budget range: $1,200\nPrimary use: coding" read as one line.
 * Each single newline in prose becomes a hard break. Blank lines (paragraphs) and fenced
 * code are left as they are.
 */
import { applyOutsideFences } from "@/lib/fence/scan";

// The character before a line's trailing spaces, or its first space when the line is only
// spaces (`(?<![^\n])`): tried from every space of a long run, the pattern was quadratic.
const SOFT_BREAK = /([^\n \t]|(?<![^\n])[ \t])[ \t]*\n(?=[^\n])/g;

export function withTypedLineBreaks(text: string): string {
  return applyOutsideFences(text, (prose) => prose.replace(SOFT_BREAK, "$1  \n"));
}
