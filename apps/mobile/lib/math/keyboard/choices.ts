import { PAD_GAP, TAB_ROW_HEIGHT } from "@/lib/math/keyboard/pad";
import { Space } from "@/lib/theme/space";

/** Where a held key's choices stand, in the pad's own coordinates. */
export type ChoicesFrame = {
  left: number;
  top: number;
  width: number;
  height: number;
  perLine: number;
  choiceWidth: number;
};

const COLUMNS = 6;
export const CHOICE_HEIGHT = Space.minTouch;
/** Around the choices, inside their card. */
export const CHOICES_PADDING = Space.xxs;
/** A finger this far off the card still picks the choice nearest it. */
const SLACK = 14;

/** The card opens right over its key, held inside the pad's sides and never above its top. */
export function choicesFrame({ row, col, count, keyHeight, padWidth }: {
  row: number;
  col: number;
  count: number;
  keyHeight: number;
  padWidth: number;
}): ChoicesFrame {
  const keyWidth = (padWidth - 2 * Space.xs - (COLUMNS - 1) * PAD_GAP) / COLUMNS;
  const perLine = count > COLUMNS ? Math.ceil(count / 2) : count;
  // One choice is no narrower than its key; more than fit side by side share the pad's width.
  const choiceWidth = Math.min(keyWidth, (padWidth - 2 * Space.xs - 2 * CHOICES_PADDING) / perLine);
  const width = perLine * choiceWidth + 2 * CHOICES_PADDING;
  const height = Math.ceil(count / perLine) * CHOICE_HEIGHT + 2 * CHOICES_PADDING;
  const keyLeft = Space.xs + col * (keyWidth + PAD_GAP);
  const keyTop = Space.xs + TAB_ROW_HEIGHT + PAD_GAP + row * (keyHeight + PAD_GAP);
  const left = Math.min(Math.max(keyLeft + (keyWidth - width) / 2, Space.xs), padWidth - Space.xs - width);
  return { left, top: Math.max(0, keyTop - PAD_GAP - height), width, height, perLine, choiceWidth };
}

/** The choice under a finger at this place in the pad, or `null` off the card. */
export function choiceAt(frame: ChoicesFrame, count: number, x: number, y: number): number | null {
  const across = x - frame.left;
  const down = y - frame.top;
  if (across < -SLACK || across > frame.width + SLACK || down < -SLACK || down > frame.height) return null;
  const clamp = (value: number, last: number) => Math.min(Math.max(Math.floor(value), 0), last);
  const line = clamp((down - CHOICES_PADDING) / CHOICE_HEIGHT, Math.ceil(count / frame.perLine) - 1);
  const place = clamp((across - CHOICES_PADDING) / frame.choiceWidth, frame.perLine - 1);
  const index = line * frame.perLine + place;
  return index < count ? index : null;
}
