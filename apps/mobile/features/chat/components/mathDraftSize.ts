import { createContext } from "react";
import type { ViewInstance } from "react-native";

import { DRAFT_TEXT_SIZE } from "@/lib/math/keyboard/draftText";
import { BODY_LINE_AT_16 } from "@/lib/math/layout";

/** The draft's text size on the math keyboard's page: a calculator's, not a message's. */
export const PAD_DRAFT_SIZE = 25;
/** The page's first line, tall enough for a fraction (two boxes and its bar), so the line stays where it was opened; at the phone's own text size, times its `fontScale`. */
export const PAD_LINE_HEIGHT = Math.ceil((2 * BODY_LINE_AT_16 * PAD_DRAFT_SIZE) / 16 + 5);

/** `base`: the draft's own text size. `size`: the size here, smaller inside a script. */
export type MathDraftSizes = { base: number; size: number };

export const MathDraftSize = createContext<MathDraftSizes>({ base: DRAFT_TEXT_SIZE, size: DRAFT_TEXT_SIZE });

/** Drawn in the user's sent bubble, which is narrower than the composer. */
export const InSentBubble = createContext(false);

/** Told where the drawn caret now stands, so a page that scrolls keeps it in view. */
export const CaretPlaced = createContext<((caret: ViewInstance) => void) | null>(null);
