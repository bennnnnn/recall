import { normalizeLiveText, sameLiveText } from "@/features/scanner/model/liveText";

/**
 * How long a steady read holds before the scanner takes the shot by itself. The frame is
 * already steady (`STABLE_READS` matching reads); this is the moment the shutter's ring turns
 * first, so a student who is still aiming can move and it waits.
 */
export const AUTO_CAPTURE_HOLD_MS = 600;

/**
 * Whether a steady read may take the shot by itself: there is one, and it is not the text the
 * last shot already took. After Retake the same problem waits for the shutter (the student
 * took it back to aim again); a different problem, or the same one once the scanner opens
 * again or the tab changes, is taken by itself.
 */
export function autoCaptureArmed(steadyText: string | null, lastShotText: string | null): boolean {
  if (!steadyText) return false;
  if (!lastShotText) return true;
  return !sameLiveText(normalizeLiveText(steadyText), normalizeLiveText(lastShotText));
}
