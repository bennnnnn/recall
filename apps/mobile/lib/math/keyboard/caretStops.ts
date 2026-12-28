/**
 * Where ← and → put the caret in a math draft.
 *
 * A stop is a gap a reader can see: before and after a symbol, and inside each
 * box of a template. The gaps inside a template's own code are not stops:
 * between `\frac` and its `{`, or between two boxes (`}{`, `}^{`). So → goes
 * from the end of a numerator straight to the start of the denominator, and
 * from a template's last box to just after the template.
 *
 * Stops stay inside one `$…$` span. The gap after the closing `$` is prose, and
 * typing there would open a second span glued to the first (`$x$$+$`).
 */

import { WHOLE_GROUP_COMMANDS } from "@/lib/math/commandName";

type TokenKind = "command" | "open" | "close" | "atom" | "side" | "end";

const COMMAND_ARGUMENT = String.raw`\\[A-Za-z]+(?![A-Za-z{]) ?`;
/**
 * One symbol too, as a cut inside it draws another: a script with no braces (`^2`, `_\alpha`; not
 * the character `\_`), a relation negated (`\not\in`), and a command whose box has none (`\sqrt2`,
 * `\vec v`, `\frac12`).
 */
export const UNBRACED_SYMBOL_SOURCE = [
  String.raw`(?<!\\)[\^_](?:${COMMAND_ARGUMENT}|[^\s\\{}$^_])`,
  String.raw`\\not(?![A-Za-z])\s*(?:\\[A-Za-z]+ ?|[^\s\\{}$])`,
  String.raw`\\(?:sqrt|vec|${[...WHOLE_GROUP_COMMANDS].join("|")})(?: ?\d| [A-Za-z]| ?${COMMAND_ARGUMENT})`,
  String.raw`\\[dt]?frac(?: ?\d ?\d| [A-Za-z] ?[\dA-Za-z]|\d ?[A-Za-z])`,
].join("|");
const UNBRACED_SYMBOL = new RegExp(UNBRACED_SYMBOL_SOURCE, "y");
/** A one-sided limit's `^{+}`, after the number it approaches: a mark the caret passes with its box. */
const SIDE = /\^\{[+-]\}(?=\})/y;
type Token = { start: number; end: number; kind: TokenKind; text: string };

/** Just after the `}` that closes the `{` at `open`, or -1. */
function groupEnd(text: string, open: number, to: number): number {
  let depth = 0;
  for (let i = open; i < to; i += 1) {
    if (text[i] === "\\") i += 1;
    else if (text[i] === "{") depth += 1;
    else if (text[i] === "}" && (depth -= 1) === 0) return i + 1;
  }
  return -1;
}

function tokenize(text: string, from: number, to: number): Token[] {
  const out: Token[] = [];
  let i = from;
  const push = (end: number, kind: TokenKind) => {
    out.push({ start: i, end, kind, text: text.slice(i, end) });
    i = end;
  };
  while (i < to) {
    const ch = text[i]!;
    const next = text[i + 1];
    if (text.startsWith("\\begin{cases}", i)) {
      push(i + 13, "command");
      continue;
    }
    if (text.startsWith("\\end{cases}", i)) {
      push(i + 11, "end");
      continue;
    }
    // Between two rows: → goes from the end of one to the start of the next.
    if (ch === "\\" && next === "\\") {
      push(i + 2, "side");
      continue;
    }
    SIDE.lastIndex = i;
    if (SIDE.test(text) && SIDE.lastIndex <= to) {
      push(SIDE.lastIndex, "side");
      continue;
    }
    UNBRACED_SYMBOL.lastIndex = i;
    if (UNBRACED_SYMBOL.test(text) && UNBRACED_SYMBOL.lastIndex <= to) {
      push(UNBRACED_SYMBOL.lastIndex, "atom");
      continue;
    }
    if (ch === "\\") {
      // Set braces are visible delimiters around a box.
      if (next === "{") {
        push(i + 2, "open");
        continue;
      }
      if (next === "}") {
        push(i + 2, "close");
        continue;
      }
      let j = i + 1;
      while (j < to && /[A-Za-z]/.test(text[j]!)) j += 1;
      // `\mathbb{R}`, `\mathrm{rad}`: one symbol, not a box to step into.
      if (WHOLE_GROUP_COMMANDS.has(text.slice(i + 1, j)) && text[j] === "{") {
        const end = groupEnd(text, j, to);
        if (end !== -1) {
          push(end, "atom");
          continue;
        }
      }
      // `\,` and other one-character commands.
      if (j === i + 1) j = Math.min(i + 2, to);
      // `\pi ` keeps its space: one atom, not two.
      if (text[j] === " " && j < to) j += 1;
      push(j, "command");
      continue;
    }
    if ((ch === "^" || ch === "_") && next === "{") {
      push(i + 2, "open");
      continue;
    }
    if (ch === "{" || ch === "(" || ch === "[") {
      push(i + 1, "open");
      continue;
    }
    if (ch === "}" || ch === ")" || ch === "]") {
      push(i + 1, "close");
      continue;
    }
    // A pasted 𝑥 is two code units, and the caret never stands between them.
    push(Math.min(i + (text.codePointAt(i)! > 0xffff ? 2 : 1), to), "atom");
  }
  return out;
}

/**
 * A gap inside a template's code: `\frac|{`, `\sin|(`, `}|{`, `}|^{`, `}|(`.
 * A symbol keeps its trailing space (`\pi `), so `π|(x)` stays a stop.
 */
function hiddenGap(left: Token, right: Token): boolean {
  if (left.kind === "side" || right.kind === "side" || right.kind === "end") return true;
  if (right.kind !== "open") return false;
  if (left.kind === "command") return right.text !== "(" || !left.text.endsWith(" ");
  return left.kind === "close" && (left.text === "}" || left.text === "]");
}

/** The `$…$` span around `caret` (start just inside the opening `$`), or null. */
function mathSpanAt(text: string, caret: number): { start: number; end: number } | null {
  let open = -1;
  for (let i = 0; i < text.length; i += 1) {
    if (text[i] !== "$") continue;
    if (open === -1) {
      open = i;
      continue;
    }
    if (caret > open && caret <= i) return { start: open + 1, end: i };
    open = -1;
  }
  if (open !== -1 && caret > open) return { start: open + 1, end: text.length };
  return null;
}

/** Where a caret set by the phone's keyboard stands on the pad: `\p|i` is inside a symbol, so before it. */
export function caretOnStop(text: string, caret: number): number {
  const stops = caretStops(text, caret);
  return stops.length === 0 || stops.includes(caret) ? caret : Math.max(...stops.filter((stop) => stop < caret));
}

/** Every place the caret may stand in the `$…$` span around `caret`, in order. */
function caretStops(text: string, caret: number): number[] {
  const span = mathSpanAt(text, caret);
  if (!span) return [];
  const tokens = tokenize(text, span.start, span.end);
  const stops = [span.start];
  for (let k = 0; k < tokens.length; k += 1) {
    const left = tokens[k]!;
    const right = tokens[k + 1];
    if (right && hiddenGap(left, right)) continue;
    stops.push(left.end);
  }
  return stops;
}

/** The caret's places from `from` to `to`, across every span and the prose between them. */
export function caretStopsBetween(text: string, from: number, to: number): number[] {
  const stops: number[] = [];
  let at = from;
  while (at <= to) {
    const span = mathSpanAt(text, at);
    if (!span) {
      // Beside a `$` a key would open a second formula against the first.
      if (text[at] !== "$" && text[at - 1] !== "$") stops.push(at);
      at += 1;
      continue;
    }
    stops.push(...caretStops(text, at).filter((stop) => stop >= at && stop <= to));
    at = span.end + 1;
  }
  return stops;
}

function step(text: string, caret: number, dir: 1 | -1): number {
  const stops = caretStops(text, caret);
  if (stops.length === 0) {
    return Math.max(0, Math.min(text.length, caret + dir));
  }
  if (dir === 1) return stops.find((stop) => stop > caret) ?? caret;
  for (let k = stops.length - 1; k >= 0; k -= 1) {
    if (stops[k]! < caret) return stops[k]!;
  }
  return caret;
}

/** → : the next visible gap, entering and leaving template boxes in reading order. */
export function caretStepRight(text: string, caret: number): number {
  return step(text, caret, 1);
}

/** ← : the previous visible gap. */
export function caretStepLeft(text: string, caret: number): number {
  return step(text, caret, -1);
}
