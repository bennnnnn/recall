/**
 * A bold label and its description, laid out without the dash between them (the owner,
 * 2026-12-12): "- **Right angle** — between the legs of length 3 and 4" read as a template.
 * The label stands on its own line and the description goes on the next, under it: in a
 * list it lines up with the label, to the right of the marker. Short or long, every item is
 * drawn alike, so a list never mixes two layouts and an item never jumps as its line types
 * (review H10, 2026-11-27). A label whose dash ends its line ("- **Angle opposite 3** —", its
 * working below) only loses the dash.
 *
 * Only list items are read: never fences, tables, headings, quotes, a paragraph, a lesson's
 * numbered steps or a range ("**1939**–1945"); a label written with a colon ("**Food:**
 * $30/day") stays as written.
 */
import { fencedLines } from "@/lib/fence/scan";

// A list marker and its indent, and an emoji before the label or none ("🏛️ **Republic**"):
// any run of symbols past ASCII, read without a u-flag class (Metro's Babel rewrites one).
// Only a list item: outside one, "**Answer** — 6" laid out on two lines read as a worked
// solution's section (review of #3036).
// Emoji only, as surrogate pairs and the symbol blocks, never a word in another script ("- Это
// **кошка** — …", review of #3036): the emoji placement's own units.
const EMOJI_UNIT = String.raw`\uD83C[\uDDE6-\uDDFF\uDF00-\uDFFF]|\uD83D[\uDC00-\uDFFF]|\uD83E[\uDC00-\uDEFF]|[\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]`;
const LEAD = String.raw`(\s*(?:[-*+]|\d{1,3}[.)])\s+(?:(?:${EMOJI_UNIT})+[ \t]+)?)`;
const LABEL = String.raw`([^*\n]{1,60}?)`;
// "**Label** — text", "**Label** – text", "**Label** - text", "**Label —** text": a dash with
// a space or the line's end after it, so a range stays whole ("**1939**–1945", "**Mon**–**Fri**",
// review of #3036); a dash inside the bold follows a space, so "**Limit as x → 5^-**" (a power)
// is no label.
const DASHED = new RegExp(
  String.raw`^${LEAD}\*\*${LABEL}(?:\*\*[ \t]*[—–-]|[ \t]+[—–-]\*\*)(?=[ \t]|$)[ \t]*(.*)$`,
);
// A lesson's numbered step ("**1. Add 3 to both sides** — addition property of equality"):
// the lesson renderer draws its reason under it from the dash (components/markdown/rules/lesson.tsx).
const STEP = /^\d+\.\s/;
const NUMERIC = /^[\d.,:/\s$€£%+-]+(?:[AaPp]\.?[Mm]\.?)?$/;
// What would open a block at a line's start ("+ − × ÷", "> means larger", "1. Add", "# 1",
// "---"): escaped, so the description stays text under its label (review of #3036).
// A "*" or "-" only as a bullet, so "*Hola* means hello" stays italic (review of #3036).
const BLOCK_START = /^(?:[-+*](?=\s|$)|[>#]|\d{1,9}[.)](?=\s|$)|=+\s*$)/;

/** One line laid out: the label, then its description under it, or the line as it was. */
function layoutLine(line: string): string {
  const match = DASHED.exec(line);
  if (!match) return line;
  const [, lead, rawLabel, rawText] = match;
  // "**Theocracy:** — text": the colon goes with the dash.
  const label = rawLabel.trim().replace(/:$/, "");
  const text = rawText.trim();
  // Two bolds joined by the dash are a range ("**9:00 AM** – **10:30 AM**"), and a label that
  // is only a number, a time or a year is one end of a range or a sum ("**1939** – 1945",
  // "**5** - 3 = 2", review of #3036): kept whole.
  if (!label || STEP.test(label) || text.startsWith("**") || NUMERIC.test(label)) return line;
  if (!text) return `${lead}**${label}**`;
  // A hard break: the description starts the next line, held in the list item by the
  // marker's width of indent (its emoji is no part of the marker).
  const indent = (/^\s*(?:[-*+]|\d{1,3}[.)])\s+/.exec(lead)?.[0] ?? "").replace(/\S/g, " ");
  const shown = BLOCK_START.test(text) ? text.replace(/^(\d{1,9})([.)])/, "$1\\$2").replace(/^([-+*>#=])/, "\\$1") : text;
  return `${lead}**${label}**\\\n${indent}${shown}`;
}

/** `content` with every bold label laid out without its dash, outside fences and tables. */
export function layoutLabelLines(content: string): string {
  if (!content.includes("**")) return content;
  const fenced = fencedLines(content);
  return content
    .split("\n")
    .map((line, index) => (fenced[index] ? line : layoutLine(line)))
    .join("\n");
}
