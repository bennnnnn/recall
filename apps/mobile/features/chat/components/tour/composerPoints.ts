/** Where the tour's finger taps on the message box and its calculator. */
import { CHAT_COMPOSER_MIN_BOTTOM_PAD, COMPOSER_CONTROL_SIZE } from "@/features/chat/model/composerLogic";
import { PAD_GAP, TAB_ROW_HEIGHT, padKeyHeight } from "@/lib/math/keyboard/pad";
import { padRows } from "@/lib/math/keyboard/pages";
import { Space } from "@/lib/theme/space";
import type { Point, Stage } from "@/lib/tourStage";

/** The composer's own padding above and below its card (chatComposerStyles). */
const COMPOSER_PAD_V = 6;

export function composerBottom({ insets }: Stage): number {
  return Math.max(insets.bottom, CHAT_COMPOSER_MIN_BOTTOM_PAD);
}

/** The composer row's buttons, from the right: Send or the mic, then the scanner. */
function trailingButton(stage: Stage, fromRight: 0 | 1): Point {
  const half = COMPOSER_CONTROL_SIZE / 2;
  return {
    x: stage.width - Space.md - Space.xs - half - fromRight * (COMPOSER_CONTROL_SIZE + Space.xxs),
    y: stage.height - composerBottom(stage) - COMPOSER_PAD_V - Space.xxs - half,
  };
}
export const sendPoint = (stage: Stage) => trailingButton(stage, 0);
export const scanPoint = (stage: Stage) => trailingButton(stage, 1);
export const plusPoint = (stage: Stage): Point => ({
  x: Space.md + Space.xs + COMPOSER_CONTROL_SIZE / 2,
  y: sendPoint(stage).y,
});

/** The first of the + menu's three rows (AttachmentSourceSheet). */
export const calculatorRowPoint = (stage: Stage): Point => ({
  x: stage.width / 3,
  y: stage.height - composerBottom(stage) - MENU_ROW * 2.5 - Space.md,
});
const MENU_ROW = Space.xl + Space.gutter;

/** The middle of a key on the calculator's first page, its pad `padHeight` tall. */
export function keyPoint(stage: Stage, padHeight: number, id: string): Point {
  const rows = padRows("basics");
  const row = rows.findIndex((cells) => cells.some((cell) => cell.kind === "insert" && cell.spec.id === id));
  const cells = rows[row] ?? [];
  const col = cells.findIndex((cell) => cell.kind === "insert" && cell.spec.id === id);
  const keyWidth = (stage.width - 2 * Space.xs - (cells.length - 1) * PAD_GAP) / cells.length;
  const keyHeight = padKeyHeight(padHeight);
  const keysTop = stage.height - composerBottom(stage) - COMPOSER_PAD_V - padHeight + Space.xs + TAB_ROW_HEIGHT + PAD_GAP;
  return {
    x: Space.xs + col * (keyWidth + PAD_GAP) + keyWidth / 2,
    y: keysTop + row * (keyHeight + PAD_GAP) + keyHeight / 2,
  };
}
