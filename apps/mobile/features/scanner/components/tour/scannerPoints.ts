/** Where the tour's finger taps on the scanner. */
import { SCANNER_SHUTTER_PX } from "@/features/scanner/model/scannerRegion";
import { Space } from "@/lib/theme/space";
import type { Point, Stage } from "@/lib/tourStage";

/** The scanner's bottom controls (MathScannerChrome). */
const scannerPad = ({ insets }: Stage) => Math.max(insets.bottom, Space.md) + Space.sm;
export const shutterPoint = (stage: Stage): Point => ({
  x: stage.width / 2,
  y: stage.height - scannerPad(stage) - SCANNER_SHUTTER_PX / 2,
});
export const scanSendPoint = (stage: Stage): Point => ({
  x: stage.width * 0.75,
  y: stage.height - scannerPad(stage) - Space.minTouch / 2,
});
