import { applyOutsideFences } from "@/lib/fence/scan";

/** A markdown link: its words, then its target (a page, a placed search, or a name's mark). */
const LINK = String.raw`\[[^\]\n]+\]\([^)\n]*\)`;
/** A link as a name: bare, or in bold (`**[Name](…)**`). */
const NAME = String.raw`(?:\*\*${LINK}\*\*|${LINK})`;
/** A bold name that carries its own colon (`**[Name](…):**`): a space is its separator. */
const COLON_NAME = String.raw`\*\*${LINK}:\*\*`;
/** Between the name and what it says of it: a dash (-, –, —) or a colon. */
const SEPARATOR = String.raw`\s*(?:[-–—]|:)\s+`;
/** A list item's marker (`1.`, `-`, `*`), or nothing for a paragraph. */
const LINE = new RegExp(
  String.raw`^(\s*(?:(?:[-*+]|\d+[.)])\s+)?)(?:(${COLON_NAME})\s+|(${NAME})${SEPARATOR})(\S.*)$`,
);

/**
 * A name a reply recommends, on its own line: "**[OPA!](…)** - Greek fare…" becomes the name,
 * then what it says of it as the next paragraph of the same item. The name alone on its line
 * is drawn with the suggestion lines' round dots under it (`NameLine`); inside a sentence a
 * link could only take the text's own thin dotted underline. Lines with no name first, and
 * code, are left as they are.
 */
export function nameLines(markdown: string): string {
  return applyOutsideFences(markdown, (prose) =>
    prose
      .split("\n")
      .map((line) => {
        const match = LINE.exec(line);
        if (!match) return line;
        const [, marker = "", colonName, name, detail] = match;
        // The detail continues the item: indented to the item's text, after a blank line.
        return `${marker}${colonName ?? name}\n\n${" ".repeat(marker.length)}${detail}`;
      })
      .join("\n"),
  );
}
