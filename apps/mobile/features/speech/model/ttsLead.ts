/**
 * The clips cloud TTS reads a reply in. The first, the "lead", is the reply's first sentence:
 * playback starts as soon as it is synthesized, and each later clip is fetched while the one
 * before it plays. Later clips are longer, so a long reply is not a request per sentence.
 */

/** The lead: the first sentence that ends at or after this many characters… */
export const TTS_LEAD_MIN_CHARS = 60;
/** …within this many; a longer first sentence is cut at a word. */
export const TTS_LEAD_MAX_CHARS = 140;
/** Every clip after the lead: ~120–160 characters, cut at a sentence when one ends there. */
export const TTS_CLIP_MIN_CHARS = 120;
export const TTS_CLIP_MAX_CHARS = 160;
const SENTENCE_ENDS = new Set([".", "!", "?", "。", "！", "？", "።"]);

type ClipSize = { min: number; max: number };

const LEAD: ClipSize = { min: TTS_LEAD_MIN_CHARS, max: TTS_LEAD_MAX_CHARS };
const CLIP: ClipSize = { min: TTS_CLIP_MIN_CHARS, max: TTS_CLIP_MAX_CHARS };

function isSentenceEnd(text: string, index: number): boolean {
  const ch = text[index] ?? "";
  if (!SENTENCE_ENDS.has(ch)) return false;
  if (ch === "。" || ch === "！" || ch === "？" || ch === "።") return true;
  return index + 1 >= text.length || text[index + 1] === " ";
}

function splitClip(plain: string, { min, max }: ClipSize): { lead: string; rest: string } {
  const normalized = plain.split(/\s+/).join(" ").trim();
  if (!normalized) return { lead: "", rest: "" };
  // A text that fits in one clip (any clip, the longest included) stays one: never a lone
  // last word or emoji read on its own after a pause and a request of its own.
  if (normalized.length <= Math.max(max, TTS_CLIP_MAX_CHARS)) {
    return { lead: normalized, rest: "" };
  }

  const window = normalized.slice(0, max);
  let cut = -1;
  for (let i = 0; i < window.length; i += 1) {
    if (!isSentenceEnd(window, i)) continue;
    cut = i + 1;
    if (cut >= min) break;
  }
  if (cut < min) {
    const space = window.lastIndexOf(" ");
    cut = space > 0 ? space : max;
  }

  const lead = normalized.slice(0, cut).trim();
  const rest = normalized.slice(cut).trim();
  if (!rest) return { lead: normalized, rest: "" };
  return { lead, rest };
}

/** Split a reply into its lead and ~120–160 character clips, so the whole page is never synthesized at once. */
export function splitTtsChunks(plain: string): string[] {
  const chunks: string[] = [];
  let remaining = plain.split(/\s+/).join(" ").trim();
  while (remaining) {
    const { lead, rest } = splitClip(remaining, chunks.length === 0 ? LEAD : CLIP);
    if (!lead) break;
    chunks.push(lead);
    remaining = rest;
  }
  return chunks;
}
