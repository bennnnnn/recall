/**
 * The user's emoji setting applied to a reply while it streams: the twin of the
 * server's finalize pass (`apps/api/app/modules/chat/emoji_placement.py`).
 *
 * The server keeps the setting on the saved reply ("A few": one emoji leads a heading
 * or label, none in a sentence). Applied only there, a "Hey bini 👋" streamed with its
 * wave and lost it when the saved reply replaced the draft. Both sides read the same
 * cases (`docs/fixtures/emoji_placement_cases.json`), so the draft is already the
 * reply that will be saved.
 */
import { fenceAfterLine, fencedLines, type OpenFence } from "@/lib/fence/scan";
import { normalizeEmojiUse } from "@/lib/responseTone";

// The server's `prompt_constants.routing.EMOJI` (emoji, flags and their joiners), as
// surrogate pairs: Metro's Babel rewrites a `u`-flag class of astral ranges, and the
// rewritten pattern matched nothing.
const EMOJI_UNIT =
  "\\uD83C[\\uDDE6-\\uDDFF\\uDF00-\\uDFFF]|\\uD83D[\\uDC00-\\uDFFF]|\\uD83E[\\uDC00-\\uDEFF]" +
  "|[\\u2600-\\u27BF\\u2B00-\\u2BFF\\uFE0F\\u200D\\u231A\\u231B\\u2328\\u23CF\\u23E9-\\u23F3\\u23F8-\\u23FA" +
  "\\u25AA\\u25AB\\u25B6\\u25C0\\u25FB-\\u25FE]";
const EMOJI = new RegExp(`(?:${EMOJI_UNIT})+`);
const EMOJI_ALL = new RegExp(`(?:${EMOJI_UNIT})+`, "g");
// An emoji with the spaces after it: "🧠 Brain" leaves "Brain", "**🧠 Brain**" "**Brain**".
const EMOJI_AND_SPACE = new RegExp(`(?:${EMOJI_UNIT})+[ \\t]*`, "g");
// A space left before a closing bold marker ("**Brain power **") or punctuation. Each run is
// read from its first space only: tried from every space, a long run of them was quadratic.
const SPACE_BEFORE_CLOSE = /(?<![ \t])[ \t]+(\*\*|__)(?=[\s.,;:!?)]|$)|(?<![ \t])[ \t]+(?=[.,;:!?)])/g;
// A heading, a list item or a bold label paragraph: its marker, then what it leads.
const LABELLED = /^(\s*(?:#{1,6}\s+|(?:[-*+]|\d{1,3}[.)])\s+)?)(.*)$/;
// A bold label opening its line, after one emoji or not: the clarify card's own example puts its
// flag first ("🇨🇭 **Switzerland — …**", the server's `_BOLD_START`).
const BOLD_START = new RegExp(`^(?:(?:${EMOJI_UNIT})+[ \\t]*)?(?:\\*\\*|__)`);
// A reply placed down to nothing stays as written ("🐐🐂🐄", the server's `place_emoji`).
const READABLE = /[\p{L}\p{N}]/u;
const INLINE_CODE = /(`+)[^`]*?\1/g;
// "### Lesson 2: Loops": a lesson keeps the emoji its own rules give it.
const LESSON = /^#{1,6}\s.*\bLesson\s+\d/m;

function outsideCode(text: string, change: (part: string) => string): string {
  let out = "";
  let last = 0;
  for (const span of text.matchAll(INLINE_CODE)) {
    const start = span.index ?? 0;
    out += change(text.slice(last, start)) + span[0];
    last = start + span[0].length;
  }
  return out + change(text.slice(last));
}

// An emoji used as a sentence break: "Hey bini 👋 How's it going?" lost its 👋 and read
// "Hey bini How's it going?". Between a word and a capitalised word it becomes a full
// stop, unless the word leads into the next ("to 🇫🇷 France") or it is a flag.
const LEADS_ON = new Set([
  "to", "in", "at", "on", "of", "from", "for", "with", "by", "about", "like", "the",
  "a", "an", "my", "your", "our", "their", "his", "her", "its", "and", "or", "i",
]);
const FLAG = /\uD83C[\uDDE6-\uDDFF]/;
// The same letters as the server's twin.
const WORD_CHAR = /[A-Za-z0-9\u00C0-\u024F']/;
const NEXT_WORD = /^[A-Z][a-z']/;
// A word longer than every lead-on word is not one: the last few letters are enough.
const WORD_KEEP = Math.max(...[...LEADS_ON].map((word) => word.length)) + 1;

/** The last `WORD_KEEP` letters of the word `text` ends with ("" when none). */
function wordEnd(text: string): string {
  let start = text.length;
  while (start > 0 && text.length - start < WORD_KEEP && WORD_CHAR.test(text[start - 1] ?? "")) {
    start -= 1;
  }
  return text.slice(start);
}

function trimBlankEnd(text: string): string {
  let end = text.length;
  while (end > 0 && (text[end - 1] === " " || text[end - 1] === "\t")) end -= 1;
  return text.slice(0, end);
}

function stripBlankEnd(pieces: string[]): void {
  while (pieces.length > 0) {
    const kept = trimBlankEnd(pieces[pieces.length - 1] ?? "");
    if (kept) {
      pieces[pieces.length - 1] = kept;
      return;
    }
    pieces.pop();
  }
}

/**
 * `part` without its emoji; one that broke two sentences becomes a full stop. The word
 * before each emoji is read from the end of the text kept so far, never by searching all
 * of it again: on a long line every emoji re-read the whole line (the server's twin).
 */
// A mark's own text: its blanks and variation marks trimmed (the server's `strip`).
function markOf(run: string): string {
  return run.replace(/^[ \t\uFE0F]+|[ \t\uFE0F]+$/g, "");
}

/** Adds the emoji of a table row (outside a fence) to `marks`. */
function addMarks(line: string, fenced: boolean, marks: Set<string>): void {
  if (fenced || !line.trimStart().startsWith("|")) return;
  for (const run of line.match(EMOJI_ALL) ?? []) marks.add(markOf(run));
}

/**
 * The marks a table of `content` holds (✅, ❌): a sentence naming one keeps it, as the
 * server's `place_emoji` does ("Counting the ✅:" read "Counting the:").
 */
function marksOf(content: string): Set<string> {
  const marks = new Set<string>();
  const fenced = fencedLines(content);
  content.split("\n").forEach((line, index) => addMarks(line, fenced[index] === true, marks));
  return marks;
}

// A line that opens a heading, a list item or a bold label: a mark at its front is its lead.
const LABELLED_LINE = /^(?:#{1,6}\s|(?:[-*+]|\d{1,3}[.)])\s|[*_]{2})/;
const A_WORD = /[\p{L}\p{N}]/u;
const REFERS_BEFORE = /\b(?:the|a|an|each|every|marked|with|as|one|all)$/i;
const REFERS_AFTER = /^[ \t]*[=:]/;
const LEADING_EMOJI = new RegExp(`^(?:${EMOJI_UNIT})+[ \\t]*`);

/**
 * A table's mark the line names: words go on after it, and it follows a word or opens a plain
 * line (a legend's "✅ = at least one six"). One ending its line ("**Answer** ✅") or leading a
 * heading, an item or a label is a decoration.
 */
function keptMark(part: string, start: number, run: string, marks: ReadonlySet<string> | undefined, labelled: boolean): boolean {
  if (!marks?.has(markOf(run)) || !A_WORD.test(part.slice(start + run.length))) return false;
  // A list's own marker ("1. ✅ Roll", "+ ✅ …") is no word before it.
  const named = part
    .slice(0, start)
    .replace(/^\s*(?:[-*+]|\d{1,3}[.)])\s+/, "")
    .replace(/^[ \t*_#>-]+|[ \t*_#>-]+$/g, "");
  if (named === "") return !labelled;
  // Referred to, never a sentence's decoration: after "the", "marked", "with", or before "=" or ":".
  return REFERS_BEFORE.test(named) || REFERS_AFTER.test(part.slice(start + run.length));
}

function dropEmoji(part: string, marks?: ReadonlySet<string>, labelled = true): string {
  const pieces: string[] = [];
  // The word the kept text ends with, and the one it ends with once its trailing blanks
  // go (each cut to `WORD_KEEP` letters).
  let wordAtEnd = "";
  let wordBeforeBlanks = "";
  let last = 0;
  for (const match of part.matchAll(EMOJI_AND_SPACE)) {
    const start = match.index ?? 0;
    if (keptMark(part, start, match[0], marks, labelled)) continue;
    const between = part.slice(last, start);
    const text = trimBlankEnd(between);
    let word: string;
    let endsOnWord: string;
    if (!text) {
      word = wordBeforeBlanks;
      endsOnWord = between ? "" : wordAtEnd;
    } else {
      word = wordEnd(text);
      if (word.length === text.length) word = (wordAtEnd + word).slice(-WORD_KEEP);
      endsOnWord = text.length === between.length ? word : "";
    }
    const end = start + match[0].length;
    const breaks =
      word !== "" &&
      !LEADS_ON.has(word.toLowerCase()) &&
      !FLAG.test(match[0]) &&
      NEXT_WORD.test(part.slice(end, end + 2));
    if (breaks) {
      if (text) pieces.push(text);
      else stripBlankEnd(pieces);
      pieces.push(". ");
      wordAtEnd = "";
      wordBeforeBlanks = "";
    } else {
      pieces.push(between);
      wordAtEnd = endsOnWord;
      wordBeforeBlanks = word;
    }
    last = end;
  }
  pieces.push(part.slice(last));
  return pieces.join("");
}

function withoutEmoji(line: string, marks?: ReadonlySet<string>): string {
  const indent = line.slice(0, line.length - line.trimStart().length);
  // Read past a leading emoji: "✅ **Answer**" opens a bold label.
  const labelled = LABELLED_LINE.test(line.slice(indent.length).replace(LEADING_EMOJI, ""));
  const body = outsideCode(line.slice(indent.length), (part) => dropEmoji(part, marks, labelled))
    .replace(SPACE_BEFORE_CLOSE, (_match, marker: string | undefined) => marker ?? "");
  return `${indent}${body}`.trimEnd();
}

function firstEmoji(text: string): string | null {
  const runs = text.replace(INLINE_CODE, " ").match(EMOJI_ALL) ?? [];
  return runs.find((run) => run.replace(/[\uFE0F\u200D]/g, "") !== "") ?? null;
}

function leadingEmoji(line: string, marks?: ReadonlySet<string>): string {
  const match = LABELLED.exec(line);
  if (!match) return withoutEmoji(line, marks);
  const lead = match[1] ?? "";
  const body = match[2] ?? "";
  const labelled = lead.trim() !== "" || BOLD_START.test(body);
  const emoji = firstEmoji(body);
  // A mark the line names stays where it is named, never led with again.
  // A mark that leads the label is its one lead; one named further on is never led with.
  const named = emoji !== null && marks?.has(markOf(emoji)) && !body.replace(/^[ \t*_]+/, "").startsWith(emoji);
  if (!labelled || emoji === null || named) return withoutEmoji(line, marks);
  // The lead is placed once: its mark is not kept again in the line.
  const rest = withoutEmoji(body, marks ? new Set([...marks].filter((mark) => mark !== markOf(emoji))) : marks);
  return rest ? `${lead}${emoji} ${rest}` : line;
}

// A keycap ("1️⃣", "#️⃣"): its number at a line's start ("1. "), its character elsewhere
// (the server's `_keycaps_as_numbers`).
const KEYCAP = /([0-9#*])\uFE0F?\u20E3/g;
const KEYCAP_ANY = /[0-9#*]\uFE0F?\u20E3/;
// A number in keycaps at a line's start, one digit or more ("1️⃣", "1️⃣0️⃣").
const KEYCAP_LEAD = /^([ \t]*)((?:[0-9]\uFE0F?\u20E3)+)[ \t]*/;
// "#️⃣" or "*️⃣" leading a line is a decoration: as its character it would start a heading.
const SIGN_KEYCAP_LEAD = /^([ \t]*)[#*]\uFE0F?\u20E3[ \t]*/;

function keycapsAsNumbers(line: string): string {
  return line
    .replace(KEYCAP_LEAD, (_m, indent: string, digits: string) => `${indent}${digits.replace(KEYCAP, "$1")}. `)
    .replace(SIGN_KEYCAP_LEAD, "$1")
    .replace(KEYCAP, "$1");
}

/** One line placed: a fenced line, a table row and a line with no emoji stay as they are. */
function placeLine(line: string, fenced: boolean, use: string, marks?: ReadonlySet<string> | null): string {
  if (fenced || line.trimStart().startsWith("|")) return line;
  const numbered = keycapsAsNumbers(line);
  if (!EMOJI.test(numbered)) return numbered;
  const kept = marks ?? undefined;
  return use === "off" ? withoutEmoji(numbered, kept) : leadingEmoji(numbered, kept);
}

/** How `text` places its emoji at `level`, or null when it stays as written (the whole-text gates). */
function placementUse(text: string, level: string | null | undefined, userWroteEmoji: boolean): string | null {
  const use = normalizeEmojiUse(level);
  if (use === "more" || (use === "off" && userWroteEmoji)) return null;
  // Read over the whole text: a lesson heading may run over a line break.
  if (use === "some" && LESSON.test(text)) return null;
  return use;
}

/** `text` with its emoji where `level` puts them (the server's `place_emoji`). */
export function placeEmoji(text: string, level: string | null | undefined, userWroteEmoji: boolean): string {
  const use = placementUse(text, level, userWroteEmoji);
  if (use === null || !(EMOJI.test(text) || KEYCAP_ANY.test(text))) return text;
  const fenced = fencedLines(text);
  const lines = text.split("\n");
  const marks = new Set<string>();
  lines.forEach((line, index) => addMarks(line, fenced[index] === true, marks));
  const placed = lines.map((line, index) => placeLine(line, fenced[index] === true, use, marks)).join("\n");
  return READABLE.test(placed) ? placed : text;
}

/**
 * The lines of the draft placed so far. A draft only grows, so each flush
 * places its new lines, not the whole reply again: `placeEmoji` is line by
 * line, given whether a fence holds the line (a lesson heading anywhere in
 * the text is read over the whole of it).
 */
type PlacedLines = {
  use: string;
  /** Raw text of the lines placed, each with its line break. */
  raw: string;
  placed: string;
  /** The fence open after them (`fencedLines`, loose). */
  open: OpenFence | null;
  /** The marks of the draft's tables they were placed with (`marksOf`), null for none. */
  marks: ReadonlySet<string> | null;
};

let placedDraft: PlacedLines | null = null;

/** Sign-out: the draft placed was the account's. */
export function clearPlacedDraft(): void {
  placedDraft = null;
}

/** The same marks: a cell's run that grew (⭐ to ⭐⭐) is another mark of the same count. */
function sameMarks(a: ReadonlySet<string>, b: ReadonlySet<string> | null): boolean {
  return a.size === (b?.size ?? 0) && [...a].every((mark) => b?.has(mark) === true);
}

/**
 * Whether `text` has a table row holding an emoji (fences not read): its marks are read again,
 * since a run cut by a flush ("| B | ⭐" of "⭐⭐") may hold an old mark (review of #3033).
 */
function hasTableMarks(text: string): boolean {
  return text.split("\n").some((line) => line.trimStart().startsWith("|") && EMOJI.test(line));
}

/** `placeEmoji(content, …)` for a draft, from the lines its last flush placed. */
function placeGrowingDraft(content: string, use: string): string {
  let done = placedDraft;
  if (!done || done.use !== use || !content.startsWith(done.raw)) {
    done = { use, raw: "", placed: "", open: null, marks: null };
  }
  // A new table mark changes how earlier sentences read: those lines are placed again. Only a
  // table row with an emoji is read for it, so a draft with none never rescans.
  if (hasTableMarks(content.slice(done.raw.length))) {
    const marks = marksOf(content);
    if (!sameMarks(marks, done.marks)) done = { use, raw: "", placed: "", open: null, marks };
  }
  const { marks } = done;
  const placeFrom = (from: number, state: { open: OpenFence | null }, upTo: number) => {
    let placed = "";
    for (let at = from; at < upTo; ) {
      const nl = content.indexOf("\n", at);
      const end = nl < 0 || nl >= upTo ? upTo : nl;
      const line = content.slice(at, end);
      const before = state.open;
      state.open = fenceAfterLine(before, line, true);
      placed += placeLine(line, before != null || state.open != null, use, marks) + (end < upTo ? "\n" : "");
      at = end + 1;
    }
    return placed;
  };
  const lineEnd = content.lastIndexOf("\n") + 1;
  if (lineEnd > done.raw.length) {
    const state = { open: done.open };
    const placed = done.placed + placeFrom(done.raw.length, state, lineEnd);
    done = { use, raw: content.slice(0, lineEnd), placed, open: state.open, marks };
  }
  placedDraft = done;
  return done.placed + placeFrom(lineEnd, { open: done.open }, content.length);
}

/**
 * The streaming draft as the saved reply will read, for the user who asked `priorUserText`.
 * `noEmoji`: the server said this reply takes none at any setting (a school question's; its
 * `composing` status), so none shows while it streams either. The phone never reads the
 * message for that itself: the server's turn readings decide it.
 */
export function placeLiveEmoji(
  content: string | undefined,
  level: string | null | undefined,
  priorUserText: string | null,
  noEmoji = false,
): string | undefined {
  if (!content) return content;
  const use = noEmoji ? "off" : placementUse(content, level, EMOJI.test(priorUserText ?? ""));
  // The draft keeps its placed text even when no letter has come yet: "🌊" first, then
  // "Water…", never flashes the 🌊. The saved reply brings back an emoji-only run.
  return use === null ? content : placeGrowingDraft(content, use);
}
