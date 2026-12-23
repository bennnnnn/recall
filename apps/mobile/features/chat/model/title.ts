import { parseUserMessageContent } from "@/lib/messageAttachments";

type ChatTitleDisplayOptions = {
  /** True while waiting for auto-generated title after first exchange. */
  generating?: boolean;
};

/** Each quote mark's kind; any two marks of one kind pair, so every language's style does. */
const QUOTE_KIND: Readonly<Record<string, string>> = {
  '"': "double", "“": "double", "”": "double", "„": "double", "‟": "double",
  "'": "single", "‘": "single", "’": "single", "‚": "single", "‛": "single",
  "«": "angle", "»": "angle", "‹": "single angle", "›": "single angle",
};
/** Marks that only open (`„Bob“`, `«Bob»`, `‚Bob‘`) and marks that only close (`“Bob”`). */
const OPENS_ONLY = new Set(["„", "‚", "«", "‹"]);
const CLOSES_ONLY = new Set(["”", "’", "»", "›"]);
/** A mark between two of these is an apostrophe (Bob's), not a quote. */
const APOSTROPHES = new Set(["'", "’"]);
const OPEN_BEFORE = /^(?:\s|[([{])?$/u;
const TITLE_TRAIL_PUNCT = new Set([".", "!", "?", ",", ";", ":"]);
const WORD_CHAR = /[\p{L}\p{N}]/u;

/**
 * Each quote mark's partner, both ways. A mark that may open or close (`"`, `“`, `‘`) opens
 * at the start, after a space, a bracket or a mark that just opened; otherwise it closes the
 * nearest open mark of its kind (German `„Bob“` closes with `“`), and with none open it opens
 * before a word (`Re:"Budget"`) and is left unpaired anywhere else.
 */
function quotePartners(value: string): Map<number, number> {
  const partners = new Map<number, number>();
  const open = new Map<string, number[]>();
  let lastOpened = -2;
  for (let at = 0; at < value.length; at += 1) {
    const mark = value[at]!;
    const kind = QUOTE_KIND[mark];
    if (!kind) continue;
    const before = value[at - 1] ?? "";
    const after = value[at + 1] ?? "";
    if (APOSTROPHES.has(mark) && WORD_CHAR.test(before) && WORD_CHAR.test(after)) continue;
    const stack = open.get(kind) ?? [];
    open.set(kind, stack);
    const opens =
      OPENS_ONLY.has(mark) ||
      (!CLOSES_ONLY.has(mark) &&
        (OPEN_BEFORE.test(before) || lastOpened === at - 1 || (stack.length === 0 && WORD_CHAR.test(after))));
    if (opens) {
      stack.push(at);
      lastOpened = at;
      continue;
    }
    const start = stack.pop();
    if (start === undefined) continue;
    partners.set(start, at);
    partners.set(at, start);
  }
  return partners;
}

/**
 * Strip quotes around the whole title, and a stray one at either edge. A quote that closes
 * one inside the title stays: `Meeting with "Bob"` keeps its last mark.
 */
function stripEdgeQuotes(value: string): string {
  const last = value.length - 1;
  if (last < 0) return value;
  const isQuote = (at: number) => QUOTE_KIND[value[at]!] !== undefined;
  const partners = quotePartners(value);
  if (isQuote(0) && partners.get(0) === last) return value.slice(1, last);
  const start = isQuote(0) && !partners.has(0) ? 1 : 0;
  const end = last > 0 && isQuote(last) && !partners.has(last) ? last : value.length;
  return value.slice(start, end);
}

// A slash is maths only beside an expression (`divides`): between bare numbers it is a
// date's or a season's ("12/25!").
const SUPERSCRIPTS = "⁰¹²³⁴⁵⁶⁷⁸⁹";
const MATHS_SIGNS = new Set(Array.from(SUPERSCRIPTS + "=+×÷^*<>≤≥≠−"));
const LOWER = /\p{Ll}/u;
const LETTER_OR_MARK = /[\p{L}\p{N}\p{M}]/u;
/** Spaces a slash may stand between ("10! / 8!"); one list with the server's. */
const SPACES = new Set([" ", "\t", "\u00a0"]);

/** A slash with a factorial or a bracket beside it, spaced or not ("10!/8!", "10! / 8!",
 * "x / (n-1)"), or a lone lowercase letter right beside it ("n/2"), not one between bare
 * numbers or words ("12/25", "and/or", "A/B", "w/ friends", "w / friends"). */
function divides(body: string): boolean {
  const chars = [" ", ...Array.from(body), " "];
  const lone = (at: number): boolean =>
    LOWER.test(chars[at]!) && !LETTER_OR_MARK.test(chars[at - 1]!) && !LETTER_OR_MARK.test(chars[at + 1]!);
  const near = (at: number, step: number): string => {
    while (at > 0 && at < chars.length - 1 && SPACES.has(chars[at]!)) at += step;
    return chars[at]!;
  };
  return chars.some((char, at) => char === "/" &&
    ("!()[]".includes(near(at - 1, -1)) || "!()[]".includes(near(at + 1, 1)) ||
      // A lone letter divides with the slash closed on both sides ("n/2", not "w/ x").
      (!SPACES.has(chars[at + 1]!) && lone(at - 1)) || (!SPACES.has(chars[at - 1]!) && lone(at + 1))));
}
const OPERAND_ENDS = new Set(Array.from(SUPERSCRIPTS + "0123456789)]"));
const LETTER_OR_NUMBER = /[\p{L}\p{N}]/u;
const TWO_LETTERS = /\p{L}\p{L}/u;

function withoutTrailingBangs(value: string): string {
  let end = value.length;
  while (end > 0 && value[end - 1] === "!") end -= 1;
  return value.slice(0, end);
}

/**
 * Whether the "!" run ending `title` is a factorial ("5!", "n!", "Simplify 10!/8!"), not a
 * sentence's mark ("Question 5!", "Tschüs!"): after a digit, a bracket or a lone lowercase
 * letter, in a title that reads as maths (one token with no word in it, or a maths sign).
 * The user's `own` title (a rename) keeps its "!" ("Evaluate 6/3!" is theirs to mean).
 * The server's rule is the same (`core/validation.keeps_factorial`), both held to
 * `docs/fixtures/title_factorial_cases.json`.
 */
function keepsFactorial(title: string, own = false): boolean {
  const body = withoutTrailingBangs(title);
  if (body === title || !body) return false;
  if (own) return true;
  const chars = Array.from(body);
  const last = chars[chars.length - 1]!;
  const prev = chars[chars.length - 2];
  const loneLetter = last >= "a" && last <= "z" && (prev === undefined || !LETTER_OR_NUMBER.test(prev));
  if (!OPERAND_ENDS.has(last) && !loneLetter) return false;
  if (!body.includes(" ")) return !TWO_LETTERS.test(body);
  const subtraction = /(?:^|\s)(?:[0-9]+|[a-z]|\)) - (?:[0-9]+|[a-z]\b|\()/u.test(body);
  return subtraction || divides(body) || chars.some((char) => MATHS_SIGNS.has(char));
}

function stripTrailingPunct(value: string, own: boolean): string {
  let end = value.length;
  while (end > 0 && TITLE_TRAIL_PUNCT.has(value[end - 1]!)) {
    if (value[end - 1] !== "!") end -= 1;
    else if (keepsFactorial(value.slice(0, end), own)) break;
    else end = withoutTrailingBangs(value.slice(0, end)).length;
  }
  return value.slice(0, end);
}

/** Strip wrapping quotes + trailing sentence punctuation until stable; `own`: the user's title. */
function unwrapChatTitle(raw: string, own = false): string {
  let title = raw.trim();
  for (;;) {
    const prev = title;
    title = stripEdgeQuotes(title).trim();
    title = stripTrailingPunct(title, own).trim();
    title = stripEdgeQuotes(title).trim();
    if (title === prev) return title;
  }
}

/** Label for chat headers, and drawer rows. */
export function displayChatTitle(
  title: string | null | undefined,
  options: ChatTitleDisplayOptions,
  t: (key: string) => string,
): string {
  const trimmed = title ? unwrapChatTitle(title, true) : "";
  if (trimmed) return trimmed;
  if (options.generating) return t("chat.title_generating");
  return t("common.untitled");
}

const PROVISIONAL_TITLE_MAX = 48;

function truncateTitle(title: string): string {
  if (title.length <= PROVISIONAL_TITLE_MAX) return title;
  return `${title.slice(0, PROVISIONAL_TITLE_MAX - 1).trimEnd()}…`;
}

/** The word an attachment-only first turn is titled with, in the app's language. */
const ATTACHMENT_TITLE_KEYS = { image: "chat.title_image", file: "chat.title_file" } as const;

type ProvisionalTitle = { line: string } | { attachment: keyof typeof ATTACHMENT_TITLE_KEYS };

function readProvisionalTitle(text: string | undefined): ProvisionalTitle | null {
  if (!text?.trim()) return null;
  const parsed = parseUserMessageContent(text);
  const caption = unwrapChatTitle(parsed.caption.split("\n")[0] ?? "");
  if (caption) return { line: truncateTitle(caption) };
  if (parsed.images.length > 0) return { attachment: "image" };
  if (parsed.files.length > 0 || parsed.hasFileAttachment) return { attachment: "file" };
  const line = unwrapChatTitle(text.trim().split("\n")[0] ?? "");
  return line ? { line: truncateTitle(line) } : null;
}

/** The title a first turn reads as, for tests: the drawer titles a line with the topic job,
 * so the app itself shows only the attachment word (`provisionalAttachmentTitle`). */
export function provisionalChatTitleForTest(text: string | undefined, t: (key: string) => string): string | null {
  const read = readProvisionalTitle(text);
  if (!read) return null;
  return "line" in read ? read.line : t(ATTACHMENT_TITLE_KEYS[read.attachment]);
}

/** Image/File only — never the user's first sentence (that is the topic job). */
export function provisionalAttachmentTitle(text: string | undefined, t: (key: string) => string): string | null {
  const read = readProvisionalTitle(text);
  return read && "attachment" in read ? t(ATTACHMENT_TITLE_KEYS[read.attachment]) : null;
}

const PLACEHOLDER_TITLES = new Set(["untitled", "new chat", "chat", "conversation", "new conversation"]);

/** Empty or boring labels still need the topic job. */
export function chatNeedsGeneratedTitle(title: string | null | undefined): boolean {
  const trimmed = unwrapChatTitle(title ?? "").toLowerCase();
  return !trimmed || PLACEHOLDER_TITLES.has(trimmed);
}

/** Trim quotes and enforce max length before PATCH /chats/{id}. */
export function sanitizeManualChatTitle(raw: string): string | null {
  const title = unwrapChatTitle(raw, true);
  if (!title || title.length > 80) return null;
  return title;
}
