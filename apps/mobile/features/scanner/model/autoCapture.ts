import { normalizeLiveText, sameLiveText } from "@/features/scanner/model/liveText";

/**
 * How long a steady read holds before the scanner takes the shot by itself. The frame is
 * already steady (`STABLE_READS` matching reads); this is the moment the shutter's ring turns
 * first, so a student who is still aiming can move and it waits.
 */
export const AUTO_CAPTURE_HOLD_MS = 600;

/** A read's numbers and signs in order ("2x + 3 = 7." gives "2 + 3 = 7"). */
function numbersAndSigns(text: string): string {
  return (text.match(/\d+(?:[.,]\d+)?|[=+\-−×÷*/^<>≤≥√]/g) ?? []).join(" ");
}

/**
 * Whether a steady read may take the shot by itself: there is one, and it is not the text the
 * last shot already took. After Retake the same problem waits for the shutter (the student
 * took it back to aim again); a different problem, or the same one once the scanner opens
 * again or the tab changes, is taken by itself. Reads count as the same problem when their
 * letters mostly match (a held phone reads a line a little differently each frame) and their
 * numbers and signs match exactly: "2x + 3 = 8" after "2x + 3 = 7" is a new problem.
 */
export function autoCaptureArmed(steadyText: string | null, lastShotText: string | null): boolean {
  if (!steadyText) return false;
  if (!lastShotText) return true;
  const steady = normalizeLiveText(steadyText);
  const last = normalizeLiveText(lastShotText);
  return numbersAndSigns(steady) !== numbersAndSigns(last) || !sameLiveText(steady, last);
}
