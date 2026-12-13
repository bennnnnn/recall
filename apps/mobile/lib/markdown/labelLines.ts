/**
 * A bold label and its description, laid out without the dash between them (the owner,
 * 2026-12-12): "- **Right angle** — between the legs of length 3 and 4" read as a template.
 * The label stands on its own line and the description goes on the next, under it: in a
 * list it lines up with the label, to the right of the marker. Short or long, every item is
 * drawn alike, so a list never mixes two layouts and an item never jumps as its line types
 * (review H10, 2026-11-27). A label whose dash ends its line ("- **Angle opposite 3** —", its
 * working below) only loses the dash.
 *
 * Fences, tables, headings, quotes and a lesson's numbered steps are never read; a label
 * written with a colon ("**Food:** $30/day") stays as written.
 */
import { fencedLines } from "@/lib/fence/scan";

// A list marker (or none) and its indent, and an emoji before the label or none ("🏛️ **Republic**"):
// any run of symbols past ASCII, read without a u-flag class (Metro's Babel rewrites one).
const LEAD = String.raw`(\s*(?:(?:[-*+]|\d{1,3}[.)])\s+)?(?:[^\x00-\x7F\s\w—–]{1,8}[ \t]+)?)`;
const LABEL = String.raw`([^*\n]{1,60}?)`;
// "**Label** — text", "**Label** – text", "**Label** - text", "**Label —** text"; a dash
// inside the bold follows a space, so "**Limit as x → 5^-**" (a power) is no label.
const DASHED = new RegExp(
  String.raw`^${LEAD}\*\*${LABEL}(?:\*\*[ \t]*(?:[—–]|-(?=[ \t]|$))|[ \t]+[—–-]\*\*)[ \t]*(.*)$`,
);
// A lesson's numbered step ("**1. Add 3 to both sides** — addition property of equality"):
// the lesson renderer draws its reason under it from the dash (components/markdown/rules/lesson.tsx).
const STEP = /^\d+\.\s/;

/** One line laid out: the label, then its description under it, or the line as it was. */
function layoutLine(line: string): string {
  const match = DASHED.exec(line);
  if (!match) return line;
  const [, lead, rawLabel, rawText] = match;
  // "**Theocracy:** — text": the colon goes with the dash.
  const label = rawLabel.trim().replace(/:$/, "");
  const text = rawText.trim();
  if (!label || STEP.test(label)) return line;
  if (!text) return `${lead}**${label}**`;
  // A hard break: the description starts the next line, held in the list item by the
  // marker's width of indent (its emoji is no part of the marker).
  const indent = (/^\s*(?:(?:[-*+]|\d{1,3}[.)])\s+)?/.exec(lead)?.[0] ?? "").replace(/\S/g, " ");
  return `${lead}**${label}**\\\n${indent}${text}`;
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
