import { ACCENTS } from "@/lib/theme/accent";
import type { Theme } from "@/lib/theme/colors";

/** The calculator's own green, for the caret, the box being filled and the answer: the same whatever accent the app wears (the owner, 2026-12-29). */
export const calculatorTones = (theme: Theme) => ACCENTS.green[theme.scheme];
