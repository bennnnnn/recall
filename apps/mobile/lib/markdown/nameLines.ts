import { applyOutsideFences } from "@/lib/fence/scan";
import { bracketLinkFinder, type BracketLink } from "@/lib/markdown/bracketLinks";
import { isLinkableName, isNameMark, isPlacedSearch, nameText } from "@/lib/markdown/replyLinks";

/** A link's target: up to its own closing bracket, holding one level of brackets of its own (a
 * mark's city, `check "New York (Greenwich Village)"`; a page such as `…/Foo_(bar)`). */
const TARGET = String.raw`(?:[^()\n]|\([^()\n]*\))*`;
/** A markdown link: its words, then its target (a page, a placed search, or a name's mark). */
const LINK = String.raw`\[[^\]\n]+\]\(${TARGET}\)`;
/** A line's links, each its words and target (`\[([^\]\n]+)\]\((TARGET)\)`), read in one pass
 * (`bracketLinkFinder`): tried from every `[`, the pattern read a long run of them to the
 * line's end again from each (quadratic). */
const lineLinks = (line: string) =>
  bracketLinkFinder(line, { urlOpen: "(", urlClose: ")", oneLine: true, nested: true });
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
  const link = lineLinks(name)(0);
  return { words: link?.label ?? "", target: link?.url ?? "" };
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
 * Where the inline code span (`` `[x](check)` ``) that opens at a backtick of `line` ends, as
 * `/(`+)[^\n]*?\1/` reads it there (its longest run of backticks first), or -1. The line's
 * backtick runs are read once: the closer is the first later run as long as the opener, or as
 * the longest later run when that is longer than half the opener; else the opener's own second
 * half closes it. Read again from every span, a long line of them was quadratic.
 */
function codeSpanReader(line: string): (at: number) => number {
  const starts: number[] = [];
  const ends: number[] = [];
  const runOf = new Int32Array(line.length).fill(-1);
  for (let k = 0; k < line.length; ) {
    if (line[k] !== "`") {
      k += 1;
      continue;
    }
    starts.push(k);
    while (line[k] === "`") runOf[k++] = starts.length - 1;
    ends.push(k);
  }
  // The longest run from each run to the line's end.
  const longestFrom = new Int32Array(starts.length + 1);
  for (let r = starts.length - 1; r >= 0; r -= 1) longestFrom[r] = Math.max(ends[r]! - starts[r]!, longestFrom[r + 1]!);
  return (at) => {
    const own = runOf[at]!;
    const run = ends[own]! - at;
    const ticks = Math.min(run, longestFrom[own + 1]!);
    if (ticks > run / 2) {
      let closer = own + 1;
      while (ends[closer]! - starts[closer]! < ticks) closer += 1;
      return starts[closer]! + ticks;
    }
    const half = Math.floor(run / 2);
    return half > 0 ? at + 2 * half : -1;
  };
}

/** `line` with each link replaced by `replace(found, link)`, past its inline code spans, which
 * stay as written: what `/(`+)[^\n]*?\1|<a link>/g` matched, leftmost first. */
function replaceLinksOutsideCode(line: string, replace: (found: string, link: BracketLink) => string): string {
  const nextLink = lineLinks(line);
  const codeSpanEnd = codeSpanReader(line);
  let out = "";
  let copied = 0;
  let i = 0;
  let link: BracketLink | null | undefined;
  while (i < line.length) {
    // The link found last is still the next one unless a code span ran past its start.
    if (link === undefined || (link !== null && link.index < i)) link = nextLink(i);
    const linkAt = link?.index ?? line.length;
    let code = -1;
    let codeEnd = -1;
    for (let tick = line.indexOf("`", i); tick >= 0 && tick < linkAt; tick = line.indexOf("`", tick + 1)) {
      codeEnd = codeSpanEnd(tick);
      if (codeEnd >= 0) {
        code = tick;
        break;
      }
    }
    if (code >= 0) {
      i = codeEnd;
      continue;
    }
    if (!link) break;
    out += line.slice(copied, link.index) + replace(line.slice(link.index, link.end), link);
    copied = i = link.end;
  }
  return out + line.slice(copied);
}

/**
 * The reply with each mark the server will leave as its words ("a taqueria", one on a
 * heading, a name's second mark: apps/api `reply_links._marked`) as those words, so only a
 * name that stays a link is drawn blue while the reply streams, and none changes colour when
 * it settles (review of #3043). It runs over the whole reply, the open line included, before
 * the stream's parts are cut: each mark depends only on the text before it, so the text it
 * gives only grows as the reply does. Marks inside code are left as written, as the server
 * leaves them. A saved reply holds no marks: it passes as it is.
 */
export function marksAsSaved(markdown: string): string {
  if (!markdown.includes("](check")) return markdown;
  const marked = new Set<string>();
  return applyOutsideFences(markdown, (prose) =>
    prose
      .split("\n")
      .map((line) => {
        const heading = line.trimStart().startsWith("#");
        return replaceLinksOutsideCode(line, (found, { label: words, url: target }) => {
          if (!isMark({ words, target })) return found;
          const name = nameText(words).toLowerCase();
          const kept = isLinkableName(words) && !heading && !marked.has(name);
          if (kept) marked.add(name);
          return kept ? found : words;
        });
      })
      .join("\n"),
  );
}

/**
 * A name a reply recommends, on its own line: "**[OPA!](…)** - Greek fare…" becomes the name,
 * in bold, then what it says of it as the next paragraph of the same item. The name is a
 * blue link with no underline; inside a sentence it would sit among the words. Lines with no
 * name first, a mark the server will leave as its words, and code, are left as they are.
 */
export function nameLines(markdown: string, { streaming = false }: { streaming?: boolean } = {}): string {
  const marked = new Set<string>();
  return applyOutsideFences(markdown, (prose) =>
    prose
      .split("\n")
      .map((line) => {
        const match = LINE.exec(line);
        const split = match && keepsLink(linkOf(match[2] ?? match[3] ?? ""), marked, streaming);
        const next = lineLinks(line);
        for (let link = next(0); link; link = next(link.end)) {
          const { label: words, url: target } = link;
          if (isMark({ words, target }) && isLinkableName(words) && !line.trimStart().startsWith("#")) {
            marked.add(nameText(words).toLowerCase());
          }
        }
        if (!match || !split) return line;
        const [, marker = "", colonName, name = "", detail] = match;
        // The detail continues the item: indented to the item's text, after a blank line.
        return `${marker}${colonName ?? boldName(name)}\n\n${" ".repeat(marker.length)}${detail}`;
      })
      .join("\n"),
  );
}
