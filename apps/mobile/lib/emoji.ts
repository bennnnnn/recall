/**
 * Emoji, as every reader of them finds them: a diagram's labels draw none
 * (`lib/mermaid/displayLabels.ts`) and a reply read aloud says none (`spokenWithoutEmoji`).
 */

import { trimTrailing } from "@/lib/textRuns";

/**
 * One emoji as shown: a keycap, or a pictograph shown as an emoji (its own presentation, or
 * asked for by U+FE0F), with the joiners, skin tones and tags (a flag such as Scotland's) that
 * build one. Plain symbols such as ©, ™ or ≥ are none.
 */
export const EMOJI =
  /(?:[0-9#*]\u{FE0F}?\u{20E3}|(?:\p{Emoji_Presentation}|\p{Extended_Pictographic}\u{FE0F})(?:\u{FE0F}|\u{200D}(?:\p{Extended_Pictographic}\u{FE0F}?)?|\p{Emoji_Modifier}|[\u{E0020}-\u{E007F}])*)/gu;

/**
 * Pictographs a voice reads by name even shown as text (❤, ✔, ☀), and flags: the ranges the
 * API strips from every Listen clip (`apps/api/app/services/spoken/spoken_text.py`). U+2776–2793
 * (❶–➓) are numbers, kept.
 */
const PICTOGRAPH =
  /[\u{2139}\u{231A}\u{231B}\u{2328}\u{23CF}\u{23E9}-\u{23F3}\u{23F8}-\u{23FA}\u{24C2}\u{25AA}\u{25AB}\u{25B6}\u{25C0}\u{25FB}-\u{25FE}\u{2600}-\u{2775}\u{2794}-\u{27BF}\u{2934}\u{2935}\u{2B05}-\u{2B07}\u{2B1B}\u{2B1C}\u{2B50}\u{2B55}\u{3030}\u{303D}\u{3297}\u{3299}\u{1F000}-\u{1FAFF}]/u;
/** What builds an emoji: variation selectors, the joiner, the keycap mark, skin tones, tags. */
const BUILDERS = /[\u{FE0E}\u{FE0F}\u{200D}\u{20E3}\u{1F3FB}-\u{1F3FF}\u{E0020}-\u{E007F}]*/u;
/** Any other symbol asked to show as an emoji (↔️, ©️). */
const ASKED = /[^\s\p{L}\p{N}_]\u{FE0F}/u;
const ONE = `(?:${EMOJI.source}|(?:${PICTOGRAPH.source}|${ASKED.source})${BUILDERS.source})`;
/** A run of emoji, with the spaces between them ("🎉 🎈 🥳"). */
const EMOJI_RUN = new RegExp(`${ONE}(?:[ \\t]*${ONE})*`, "gu");
/** A digit's keycap reads as the digit; 🔟 as 10. */
const DIGIT_KEYCAP = /([0-9])\u{FE0F}?\u{20E3}/gu;
const KEYCAP_TEN = /\u{1F51F}/gu;

/** A sentence's or a clause's stop: after an emoji it stays; after nothing, it goes too. */
const STOPS = new Set([".", "!", "?", ",", ";", ":", "…", "。", "！", "？", "።", "፣", "፤"]);
/** A closing mark takes no space before it ("(🎉)" leaves "()", not "( )"). */
const CLOSERS = new Set([")", "]", "}", "»", "”", "’", '"', "'"]);

function isBlank(ch: string): boolean {
  return ch === "" || /\s/.test(ch);
}

/** A space where an emoji stood between two words; none at a line's edge or before a stop. */
function spaceBetween(last: string, following: string): string {
  if (isBlank(last) || isBlank(following)) return "";
  return CLOSERS.has(following) || STOPS.has(following) ? "" : " ";
}

/**
 * `text` as a voice is given it: no emoji, its sentences whole. Kokoro reads an emoji by its
 * name ("Great job party popper"; 🌱 in Spanish as "planta joven"), and so does the phone's
 * own voice. The space before an emoji goes with it ("Done 🎉." is "Done."), one between words
 * stays ("Great🎉job" is "Great job"), and a sentence that was only emoji goes with its stop
 * ("Great job. 🎉. Next" is "Great job. Next"), so clips still split at sentences. A digit's
 * keycap reads as the digit ("1️⃣" is "1"). Letters in every script, digits, °, %, ±, maths
 * arrows and signs stay. The API strips the same (`docs/fixtures/spoken_emoji_cases.json`).
 */
export function spokenWithoutEmoji(text: string): string {
  const keyed = text.replace(KEYCAP_TEN, "10").replace(DIGIT_KEYCAP, "$1");
  const pieces: string[] = [];
  let last = "";
  let pos = 0;
  for (const match of keyed.matchAll(EMOJI_RUN)) {
    const start = match.index ?? 0;
    const before = trimTrailing(keyed.slice(pos, start), (ch) => ch === " " || ch === "\t");
    if (before) {
      pieces.push(before);
      last = before.slice(-1);
    }
    let after = start + match[0].length;
    while (keyed[after] === " " || keyed[after] === "\t") after += 1;
    let stopEnd = after;
    while (stopEnd < keyed.length && STOPS.has(keyed[stopEnd] ?? "")) stopEnd += 1;
    // "Done 🎉." keeps its stop; "Great job. 🎉." (a sentence of emoji alone) does not.
    if (stopEnd > after && !isBlank(last) && !STOPS.has(last)) {
      pieces.push(keyed.slice(after, stopEnd));
      last = keyed[stopEnd - 1] ?? "";
    }
    const space = spaceBetween(last, keyed[stopEnd] ?? "");
    if (space) {
      pieces.push(space);
      last = space;
    }
    pos = stopEnd;
  }
  pieces.push(keyed.slice(pos));
  return pieces.join("");
}
