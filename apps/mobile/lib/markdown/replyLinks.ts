/**
 * A reply's links, as the phone reads them.
 *
 * The reply's model marks each name it recommends to look up, `[Zuni Café](check "San
 * Francisco")`, and the server alone places it when the reply is saved: its own site from the
 * turn's search results, else Maps for a place, else a search (apps/api
 * `modules/chat/name_links.py`, `reply_links.py`). While the reply streams a mark the server
 * will link (a name, not "a taqueria"; not on a heading; the first time only: `nameLines`) is
 * drawn blue but not tappable, and any other mark as its words; the saved reply's link can be
 * tapped once it settles. docs/fixtures/name_links.json holds what the server writes.
 */

import { replaceBracketLinks } from "@/lib/markdown/bracketLinks";

/** The address the reply's model writes for a name to look up (the API's `CHECK_MARKER`). */
const CHECK_MARKER = "check";

/** A name still marked to look up: the reply is streaming, and the server has not placed it. */
export function isNameMark(href: string): boolean {
  const target = href.trim().toLowerCase();
  return target === CHECK_MARKER || target.startsWith(`${CHECK_MARKER}:`) || target.startsWith(`${CHECK_MARKER}%3a`);
}

/** Fix model output where markdown links use $url$ instead of (url).
 * Only fires when the delimited content looks like a URL — otherwise adjacent
 * inline math spans merge: `$x \in [0,2]$ \times $y \in [1,3]$` would turn
 * `[0,2]$ \times $` into `[0,2]( \times )`, leaking the `$` delimiters and
 * painting `0,2` as a blue link. */
export function repairBrokenMarkdownLinks(content: string): string {
  // `/\[([^\]\n]+)\]\$([^$\n]+?)\$/g`, read in one pass (`replaceBracketLinks`).
  return replaceBracketLinks(content, { urlOpen: "$", urlClose: "$", oneLine: true }, (full, label, url) =>
    looksLikeUrl(url) ? `[${label}](${url})` : full,
  );
}

function looksLikeUrl(s: string): boolean {
  const t = s.trim();
  if (!t) return false;
  return /:\/\//.test(t) || /^www\./i.test(t) || /^\.{0,2}\//.test(t);
}

// The API's `name_links.is_a_name`, read the same way (docs/fixtures/name_links.json `names`).
const NAME_WORDS_MAX = 8;
const NAME_CHARS_MAX = 80;

/** A link's words as the name they say: no emphasis marks, curly quotes straight, one space
 * between words (the API's `name_text`). */
export function nameText(words: string): string {
  return words.replace(/[*_`]+/g, "").replace(/[‘’]/g, "'").replace(/[“”]/g, '"')
    .split(/\s+/).filter(Boolean).join(" ");
}

/** Whether a mark's words name a thing the server links when the reply is saved: a letter, and
 * a capital or a digit in a script with case ("Zuni Café", "CS50"); not "a taqueria", "1" or a
 * sentence, and not a web address as its own words. The server decides; this only lets a
 * streaming reply lay a mark out as the saved one will be (`nameLines`). */
export function isLinkableName(words: string): boolean {
  if (/^\s*<?https?:\/\//i.test(words)) return false;
  const text = nameText(words);
  const chars = Array.from(text);
  if (!text || chars.length > NAME_CHARS_MAX || text.split(" ").length > NAME_WORDS_MAX) return false;
  if (!chars.some((char) => /\p{L}/u.test(char))) return false;
  const cased = chars.filter((char) => char.toLowerCase() !== char.toUpperCase());
  return cased.length === 0 || chars.some((char) => /\p{Nd}/u.test(char) || (char !== char.toLowerCase() && char === char.toUpperCase()));
}

/**
 * A Google search or Maps link the server placed for a name (apps/api `name_links.py`): it
 * stays the name's blue link, never a preview card of google.com.
 */
export function isPlacedSearch(href: string): boolean {
  try {
    const url = new URL(href);
    const host = url.hostname.toLowerCase().replace(/^www\./, "");
    if (host === "maps.google.com") return true;
    return host === "google.com" && (url.pathname.startsWith("/maps") || url.pathname.startsWith("/search"));
  } catch (error) {
    if (error instanceof TypeError) return false;
    throw error;
  }
}
