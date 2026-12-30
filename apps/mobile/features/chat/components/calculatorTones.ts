import { ACCENTS } from "@/lib/theme/accent";
import type { Theme } from "@/lib/theme/colors";

/** The calculator's own green, for the answer: the same whatever accent the app wears. */
export const calculatorTones = (theme: Theme) => ACCENTS.green[theme.scheme];
