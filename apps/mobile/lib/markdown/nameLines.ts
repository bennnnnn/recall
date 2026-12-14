import { applyOutsideFences } from "@/lib/fence/scan";
import { isLinkableName, isNameMark, isPlacedSearch, nameText } from "@/lib/markdown/replyLinks";

/** A link's target: up to its own closing bracket, holding one level of brackets of its own (a
 * mark's city, `check "New York (Greenwich Village)"`; a page such as `…/Foo_(bar)`). */
const TARGET = String.raw`(?:[^()\n]|\([^()\n]*\))*`;
/** A markdown link: its words, then its target (a page, a placed search, or a name's mark). */
const LINK = String.raw`\[[^\]\n]+\]\(${TARGET}\)`;
/** The link's words and target, read back from a name. */
const LINK_PARTS = new RegExp(String.raw`\[([^\]\n]+)\]\((${TARGET})\)`);
/** Every link on a line, to note which names it marked. */
const LINKS = new RegExp(LINK_PARTS.source, "g");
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

type Link = { words: string; target: string };

function linkOf(name: string): Link {
  const [, words = "", target = ""] = LINK_PARTS.exec(name) ?? [];
  return { words, target };
}

/** A name's mark, still in a streaming reply (`check "City"`): its first word is the marker. */
function isMark(link: Link): boolean {
  return isNameMark(link.target.trim().split(/\s/, 1)[0] ?? "");
}

/**
 * Whether a name keeps its link once the reply is saved, so a streaming reply lays it out as
 * the saved one is. A saved reply's links are the server's. While it streams, a mark keeps one
 * when the server will place it (a name, the first time: apps/api `reply_links._marked`), and
 * an address only when it is a search or Maps link: one the model wrote is kept only if the
 * turn's results gave it, which the phone cannot tell, and is most often its words alone.
 */
function keepsLink(link: Link, marked: Set<string>, streaming: boolean): boolean {
  if (isMark(link)) return isLinkableName(link.words) && !marked.has(nameText(link.words).toLowerCase());
  return !streaming || isPlacedSearch(link.target.trim().split(/\s/, 1)[0] ?? "");
}

/** Whether `line` puts a linked name first (`1. **[Name](…)** - …`): a line `nameLines` may
 * split, which a streaming reply's parts read across (`streamSegments`). */
export function isNameLine(line: string): boolean {
  return LINE.test(line);
}

/** The name on its own line in bold (`**[Name](…)**`), however the reply wrote it: a bare link
 * alone in its paragraph would be drawn as a link's preview card. */
function boldName(name: string): string {
  if (name.startsWith("**")) return name;
  const { words, target } = linkOf(name);
  return `**[${words.replace(/\*\*/g, "")}](${target})**`;
}

/**
 * A name a reply recommends, on its own line: "**[OPA!](…)** - Greek fare…" becomes the name,
 * in bold, then what it says of it as the next paragraph of the same item. The name is a
 * blue link with no underline; inside a sentence it would sit among the words. Lines with no
 * name first, a mark the server will leave as its words, and code, are left as they are.
 * While the reply streams, a mark the server will leave as its words ("a taqueria", one on a
 * heading, a name's second mark) is its words already, so only a name that stays a link is
 * drawn blue and none changes colour when the reply settles (review of #3043).
 */
export function nameLines(markdown: string, { streaming = false }: { streaming?: boolean } = {}): string {
  const marked = new Set<string>();
  return applyOutsideFences(markdown, (prose) =>
    prose
      .split("\n")
      .map((written) => {
        const first = LINE.exec(written);
        const split = first && keepsLink(linkOf(first[2] ?? first[3] ?? ""), marked, streaming);
        const heading = written.trimStart().startsWith("#");
        const line = written.replace(LINKS, (link, words: string, target: string) => {
          if (!isMark({ words, target })) return link;
          const name = nameText(words).toLowerCase();
          const kept = isLinkableName(words) && !heading && !marked.has(name);
          if (kept) marked.add(name);
          return kept || !streaming ? link : words;
        });
        const match = line === written ? first : LINE.exec(line);
        if (!match || !split) return line;
        const [, marker = "", colonName, name = "", detail] = match;
        // The detail continues the item: indented to the item's text, after a blank line.
        return `${marker}${colonName ?? boldName(name)}\n\n${" ".repeat(marker.length)}${detail}`;
      })
      .join("\n"),
  );
}
