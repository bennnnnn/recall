/**
 * Where the closed text of a streaming reply may be cut so each part is
 * preprocessed once.
 *
 * `preprocessMarkdown` is a chain of ~45 passes over the whole text. Run on a
 * growing reply each time a line closes, it does work that grows with the
 * square of the reply. Most passes read a line, its neighbours or one
 * paragraph, so the text splits into parts that preprocess the same apart as
 * together. A few passes read further, and a cut must not separate what they
 * read together:
 *
 * - fences, display maths, `\(…\)` and `\[…\]`: a cut lands outside them, and
 *   only between fences every pass reads alike (indented 3 spaces at most, no nesting);
 * - code spans (`protectMathEscapes` pairs ticks across lines): every line's
 *   ticks pair on that line;
 * - a worked reply (`separateStandaloneBoldLines` reads a bold Given or Required
 *   label anywhere in the reply to decide a law-name heading): no cut after one
 *   in its prose region, a part after it is preprocessed as worked
 *   (`workedAbove`), and the first one arriving after a bold label merges the
 *   parts back into one (from the reply's start; from the region's start for a
 *   label only this scan's looser pattern reads);
 * - an Answer heading looks ahead for its card (`attachAnswerHeadingToFence`),
 *   and a check section runs until a heading (`layoutCheckVerificationLines`);
 * - the step repair (`dedentMisindentedMarkdownSteps`) reads the open list across
 *   blank lines to tell a misplaced step from the list's own member: no cut before
 *   an indented line while a list item is open (a line at the margin starts afresh);
 * - `<details>` pairs with the next `</details>`: no cut while one waits for it;
 * - a fence indented 4 spaces or more is code to strict readers and a fence to
 *   loose ones: no cut until it closes (a marker inside it the readers read two
 *   ways stops the cuts);
 * - bare Vega JSON and molecule pairs are read across the whole reply: a reply
 *   with either is not cut from there on. A chart's `"$schema"` inside a ```
 *   fence is that fence's text, read with it alone.
 *
 * A cut that passes those guards is still checked: the open part and the text
 * after the cut must preprocess the same apart as together.
 */
import { isAnswerLang, isExplicitCodeLang } from "@/lib/copyBlock";
import { isMathFenceLang, isStructuredFenceLang } from "@/lib/fence/registry";
import { escapedAt } from "@/lib/markdown/inlineCode";
import { isNameLine } from "@/lib/markdown/nameLines";
import { ANSWER_WORDS_SOURCE } from "@/lib/markdown/workedWords";
import { ENGLISH_OPENING_HEADINGS, isWorkedReply } from "@/lib/markdown/workoutSection";
import { isMathFenceInterruptLine } from "@/lib/math/fenceRetag";
import { isSpaceChar, trimTrailing } from "@/lib/textRuns";

type OpenFence = { char: "`" | "~"; len: number; durable: boolean; mathLike: boolean };

type SegmentHooks = {
  /** Preprocess the open part cut at `start` and compare; cut and return true when they agree. */
  tryCut: (start: number) => boolean;
  /** Merge the parts that start at or after `start` back into the open part; its new start. */
  rewind: (start: number) => number;
};

export type SegmentScanState = {
  /** Raw offset folded in so far, always a line start. */
  scannedLen: number;
  /** Where the open part begins: the last cut, or 0. */
  segmentStart: number;
  /** A construct some pass reads across the whole reply: no more cuts. */
  poisoned: boolean;
  fence: OpenFence | null;
  /** A fence indented 4 spaces or more, which readers read two ways: no cut until it closes. */
  looseFence: { char: "`" | "~"; len: number } | null;
  /** `<details>` tags still awaiting their `</details>`: no cut while one waits. */
  detailsOpen: number;
  /** Where the prose region began: after the last fence no pass rewrites. */
  regionStart: number;
  /** The region has a bold Given or Required label… */
  regionWorked: boolean;
  /** …or a bold line over another line (a law-name heading, when worked). */
  regionLawHeading: boolean;
  /** The reply holds a Given or Required label as `isWorkedReply` reads it. */
  replyWorked: boolean;
  /** A bold label anywhere in the reply so far: a law-name heading once the reply is worked
   * (one over a blank line or a maths fence too, which the passes may still join to it). */
  replyBoldLabel: boolean;
  /** Inside a "You can check" section (until a heading). */
  inCheck: boolean;
  /** Since the open part began: a line whose code ticks do not pair on it. */
  unpairedTicks: boolean;
  parenOpen: boolean;
  bracketOpen: boolean;
  /** Lines an Answer heading may still look down for its card (0 when none waits). */
  answerLookahead: number;
  /** The last non-blank line was a bold label. */
  prevBoldLabel: boolean;
  /** The last line was a list item or an indented line of one. */
  prevListLine: boolean;
  /** A list item is open: no line at the margin but a list item since the last one. */
  listOpen: boolean;
  prevBlank: boolean;
  lastNonBlank: string;
};

/** An Answer heading looks up to 6 lines ahead for its card; keep a margin. */
const ANSWER_LOOKAHEAD_LINES = 12;
/** Molecule pairs are read across the whole reply wherever they are, and so are names marked
 * to look up: a name goes on its own line only at its first mark (`nameLines`). */
const POISON_RE = /molecule3d|\]\(\s*check\b/i;

/** A line no cut may follow: one read across the whole reply, or a linked name a streaming
 * reply lays out by its own rule (`nameLines`), which the settled reply reads again. */
function poisons(line: string): boolean {
  return POISON_RE.test(line) || isNameLine(line);
}
/** Bare Vega JSON is wrapped by a scan that reads the whole reply; inside a ``` fence it is
 * the fence's text (`retagVegaFences` reads that fence alone). */
const VEGA_SCHEMA_RE = /"\$schema"/;
/** `<details>` pairs with the next `</details>` across lines (`convertDetailsBlocks`). */
const DETAILS_TAG_RE = /<(\/?)details\b/gi;
/** A fence marker every pass reads alike: at most 3 spaces in (4 or more is code to strict
 * readers and a fence to loose ones), and no tick or tilde after it. */
const CLEAN_FENCE_RE = /^( {0,3})(`{3,}|~{3,})([^`~]*)$/;
/** A fence marker indented 4 spaces or more: a fence to loose readers, code to strict ones. */
const INDENTED_FENCE_RE = /^(?: {4,}|[ ]*\t[ \t]*)(`{3,}|~{3,})([^`~]*)$/;
/** A line that opens with "Answer", or holds an Answer heading a pass may break out of it. */
const ANSWER_OPENING_RE = new RegExp(String.raw`^[\s#*]*(?:${ANSWER_WORDS_SOURCE})`, "iu");
const ANSWER_HEADING_IN_LINE_RE = new RegExp(String.raw`#{1,6}[ \t]*(?:\*\*)?(?:${ANSWER_WORDS_SOURCE})`, "iu");
const WORKED_RE = new RegExp(String.raw`^\s*\*\*\s*(?:${ENGLISH_OPENING_HEADINGS.join("|")})\b`);
const BOLD_LABEL_RE = /^\s*\*\*[^*\n]+\*\*\s*(?:`[^`\n]*`\s*)?$/;
/** A top-level list item: the passes read it apart from the item above it. */
const LIST_ITEM_RE = /^(?:[-*+]|\d{1,9}[.)])[ \t]/;
const INDENTED_RE = /^[ \t]+\S/;
/** A list item at any indent. */
const ANY_LIST_ITEM_RE = /^[ \t]*(?:[-*+]|\d{1,9}[.)])[ \t]/;
/** Fences whose languages tables, prose and maths passes may unwrap or inline. */
const UNWRAPPED_CODE_LANGS = new Set(["markdown", "md", "table", "json"]);

export function emptySegmentScan(): SegmentScanState {
  return {
    scannedLen: 0,
    segmentStart: 0,
    poisoned: false,
    fence: null,
    looseFence: null,
    detailsOpen: 0,
    regionStart: 0,
    regionWorked: false,
    regionLawHeading: false,
    replyWorked: false,
    replyBoldLabel: false,
    inCheck: false,
    unpairedTicks: false,
    parenOpen: false,
    bracketOpen: false,
    answerLookahead: 0,
    prevBoldLabel: false,
    prevListLine: false,
    listOpen: false,
    prevBlank: true,
    lastNonBlank: "",
  };
}

/** A fence every later pass keeps as a fence, so the prose before it is its own region. */
function isDurableFence(info: string): boolean {
  const lang = (info.trim().split(/\s/)[0] ?? "").toLowerCase();
  if (!lang || isMathFenceLang(lang)) return false;
  if (isAnswerLang(lang) || isStructuredFenceLang(lang)) return true;
  return isExplicitCodeLang(lang) && !UNWRAPPED_CODE_LANGS.has(lang);
}

/** Unescaped code tick runs on a line pair in order, each with one of its length. */
function ticksPairOnLine(line: string): boolean {
  let open = 0;
  for (let i = line.indexOf("`"); i >= 0; ) {
    let end = i + 1;
    while (line[end] === "`") end += 1;
    const escaped = escapedAt(line, i);
    if (!escaped) {
      if (open === 0) open = end - i;
      else if (open === end - i) open = 0;
      else return false;
    }
    i = line.indexOf("`", escaped ? i + 1 : end);
  }
  return open === 0;
}

/** Lazy pairing, as the display-maths regexes read it: an opener waits for the next closer. */
export function pairLazily(line: string, open: boolean, opener: string, closer: string): boolean {
  let pending = open;
  for (let i = 0; i < line.length; ) {
    const next = pending ? line.indexOf(closer, i) : line.indexOf(opener, i);
    if (next < 0) break;
    pending = !pending;
    i = next + 2;
  }
  return pending;
}

/** A check section's label ("For x = 3:") holds its state over the blank lines after it. */
function endsWithCheckLabel(line: string): boolean {
  return trimTrailing(line, (ch) => ch === "*" || ch === "$" || isSpaceChar(ch)).endsWith(":");
}

/** Whether the guards allow a cut before `line`, given the state of the text above it. */
function guardsAllowCut(state: SegmentScanState, line: string): boolean {
  return (
    !state.poisoned &&
    state.fence === null &&
    state.looseFence === null &&
    state.detailsOpen === 0 &&
    (state.prevBlank || (state.prevListLine && LIST_ITEM_RE.test(line))) &&
    !(state.listOpen && INDENTED_RE.test(line)) &&
    !state.regionWorked &&
    !state.inCheck &&
    !state.unpairedTicks &&
    !state.parenOpen &&
    !state.bracketOpen &&
    state.answerLookahead === 0 &&
    !endsWithCheckLabel(state.lastNonBlank)
  );
}

/** Fold a line that holds a fence marker; false for any other line. `next` is where the next line starts. */
function foldFenceLine(state: SegmentScanState, line: string, next: number): boolean {
  if (!line.includes("```") && !line.includes("~~~")) return false;
  const deep = INDENTED_FENCE_RE.exec(line);
  if (state.looseFence) {
    // Only its own closer, indented as it was, ends it; any other marker the readers
    // read two ways (a loose reader closes it at a margin ```, a strict one opens one there).
    const closes = deep && deep[1]![0] === state.looseFence.char &&
      deep[1]!.length >= state.looseFence.len && !(deep[2] ?? "").trim();
    if (closes) state.looseFence = null;
    else state.poisoned = true;
    return true;
  }
  const match = CLEAN_FENCE_RE.exec(line);
  if (!match) {
    // An indented fence at the top level: code to strict readers, a fence to loose ones. Both
    // read its lines as code and agree again once it closes.
    if (deep && !state.fence) {
      state.looseFence = { char: deep[1]![0] as "`" | "~", len: deep[1]!.length };
      return true;
    }
    state.poisoned = true;
    return true;
  }
  const indented = match[1] !== "";
  const marker = match[2]!;
  const info = match[3] ?? "";
  const char = marker[0] as "`" | "~";
  if (!state.fence) {
    // An indented fence sits in a list item, whose passes may still move it: never a region's end.
    const lang = (info.trim().split(/\s/)[0] ?? "").toLowerCase();
    state.fence = {
      char,
      len: marker.length,
      durable: !indented && isDurableFence(info),
      // The passes may treat a bare or maths fence as maths (retagMathAndDiagramFences).
      mathLike: !lang || isMathFenceLang(lang),
    };
    return true;
  }
  if (char !== state.fence.char || marker.length < state.fence.len || info.trim()) {
    // A marker inside a fence body: the passes disagree about where it ends.
    state.poisoned = true;
    return true;
  }
  if (state.fence.durable) {
    state.regionStart = next;
    state.regionWorked = false;
    state.regionLawHeading = false;
  }
  state.fence = null;
  return true;
}

function foldProseLine(state: SegmentScanState, line: string, hooks: SegmentHooks): void {
  if (!ticksPairOnLine(line)) state.unpairedTicks = true;
  state.parenOpen = pairLazily(line, state.parenOpen, "\\(", "\\)");
  state.bracketOpen = pairLazily(line, state.bracketOpen, "\\[", "\\]");
  if (state.prevBoldLabel && !state.prevBlank) state.regionLawHeading = true;
  if (!WORKED_RE.test(line)) return;
  state.regionWorked = true;
  // The first one makes the whole reply worked: bold labels preprocessed as an
  // unworked reply's are preprocessed again.
  const first = !state.replyWorked && isWorkedReply(line);
  if (first) state.replyWorked = true;
  const from =
    first && state.replyBoldLabel ? 0 : state.regionLawHeading ? state.regionStart : null;
  if (from !== null && state.segmentStart > from) state.segmentStart = hooks.rewind(from);
}

/** Fold one complete raw line into the state. */
/** Follow `<details>` tags on a line no clean fence holds (the passes pair them in its prose). */
function foldDetailsTags(state: SegmentScanState, line: string): void {
  if (!/details/i.test(line)) return;
  for (const tag of line.matchAll(DETAILS_TAG_RE)) {
    state.detailsOpen = tag[1] ? Math.max(0, state.detailsOpen - 1) : state.detailsOpen + 1;
  }
}

/** A chart's `"$schema"` inside a ``` fence is that fence's text; anywhere else it may be bare
 * Vega JSON, which a pass reads across the whole reply. */
function schemaReadsWholeReply(state: SegmentScanState, line: string): boolean {
  if (!VEGA_SCHEMA_RE.test(line)) return false;
  const fence = state.fence;
  return !(fence && fence.char === "`" && fence.len === 3);
}

function foldLine(state: SegmentScanState, line: string, next: number, hooks: SegmentHooks): void {
  if (poisons(line) || schemaReadsWholeReply(state, line)) state.poisoned = true;
  if (!state.fence) foldDetailsTags(state, line);
  // A step line inside a maths fence (or one the passes may make maths): they close it there
  // (closeInterruptedMathFences), so its closer below would read as an opener to them.
  if (state.fence?.mathLike && isMathFenceInterruptLine(line)) state.poisoned = true;
  const blank = line.trim() === "";
  const fenceLine = foldFenceLine(state, line, next);
  const inLooseFence = state.looseFence !== null;
  if (!fenceLine && !state.fence && !inLooseFence && !blank) foldProseLine(state, line, hooks);
  const compact = line.replace(/\*/g, "").trim().toLowerCase();
  if (compact.startsWith("you can check")) state.inCheck = true;
  else if (line.trim().startsWith("#")) state.inCheck = false;
  if (fenceLine) state.answerLookahead = 0;
  else if (!state.fence && !inLooseFence && (ANSWER_OPENING_RE.test(line) || ANSWER_HEADING_IN_LINE_RE.test(line))) state.answerLookahead = ANSWER_LOOKAHEAD_LINES;
  else if (!blank) state.answerLookahead = Math.max(0, state.answerLookahead - 1);
  const prose = !blank && !fenceLine && !state.fence && !inLooseFence;
  state.prevListLine = prose && (LIST_ITEM_RE.test(line) || INDENTED_RE.test(line));
  if (prose && ANY_LIST_ITEM_RE.test(line)) state.listOpen = true;
  else if (prose && !INDENTED_RE.test(line)) state.listOpen = false;
  if (!blank) {
    state.prevBoldLabel = !state.fence && !inLooseFence && !fenceLine && BOLD_LABEL_RE.test(line);
    // Only labels before the first Given: a part after it is preprocessed as worked already.
    if (state.prevBoldLabel && !state.replyWorked) state.replyBoldLabel = true;
    state.lastNonBlank = line;
  }
  state.prevBlank = blank;
}

/**
 * Whether `text` holds a line that changes how parts cut before it preprocess:
 * a bold Given or Required label (its region's parts merge back into one) or a
 * construct some pass reads across the whole reply.
 */
export function readsBackAcrossCuts(text: string): boolean {
  return text
    .split("\n")
    .some(
      (line) =>
        WORKED_RE.test(line) ||
        poisons(line) ||
        VEGA_SCHEMA_RE.test(line) ||
        /<\/?details\b/i.test(line),
    );
}

/** A new open part starts at `start`: what was read about the old one no longer applies. */
function startSegment(state: SegmentScanState, start: number): void {
  state.segmentStart = start;
  state.unpairedTicks = false;
}

/**
 * Fold the complete lines of `content` up to `stableLen` (a line start) into
 * `prev`, offering every allowed cut to `hooks.tryCut`. The text must only
 * have grown since `prev` was made.
 */
export function advanceSegmentScan(
  prev: SegmentScanState,
  content: string,
  stableLen: number,
  hooks: SegmentHooks,
): SegmentScanState {
  const state = { ...prev };
  let pos = state.scannedLen;
  while (pos < stableLen) {
    const nl = content.indexOf("\n", pos);
    if (nl < 0 || nl >= stableLen) break;
    const line = content.slice(pos, nl);
    if (line.trim() !== "" && pos > state.segmentStart && guardsAllowCut(state, line) && hooks.tryCut(pos)) {
      startSegment(state, pos);
    }
    foldLine(state, line, nl + 1, hooks);
    pos = nl + 1;
  }
  state.scannedLen = pos;
  return state;
}
