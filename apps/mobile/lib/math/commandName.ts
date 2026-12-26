import { TEXT_STYLE_COMMANDS } from "@/lib/math/textMarkers";

/**
 * A word command (`\rfloor`, `\alpha`) runs to its first non-letter, so a letter written
 * right after it joins its name: `\rfloor` then `y` reads as `\rfloory`, a command nobody
 * wrote. A space ends the name, as the keyboard's `\pi ` does.
 */
export function joinsCommandName(before: string, after: string): boolean {
  return /\\[A-Za-z]+$/.test(before) && /^[A-Za-z]/.test(after);
}

/** Commands drawn whole with their group, no box the caret steps into (`\bar{x^2}`). */
// Only a pasted draft holds the accents and most of the fonts: the preview has no box for them.
export const WHOLE_GROUP_COMMANDS = new Set([
  ...TEXT_STYLE_COMMANDS, "mathbb", "mathrm", "text", "operatorname", "textrm", "textbf", "textit", "mathfrak", "bar", "hat", "tilde", "dot", "ddot", "check", "breve", "acute", "grave",
  "widehat", "widetilde", "overline", "underline", "overrightarrow", "overbrace", "underbrace", "boxed", "cancel",
]);
