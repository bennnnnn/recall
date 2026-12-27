import { AUTO_CAPTURE_HOLD_MS } from "@/features/scanner/model/autoCapture";

/**
 * How often the live scanner reads a camera frame. Read back to back, ML Kit ran text
 * recognition up to 30 times a second for as long as the scanner stayed open, warming
 * the phone, though three equal reads settle the text: at this rate, in under half a
 * second.
 */
export const LIVE_READ_INTERVAL_MS = 150;

/**
 * Slower once nothing changes: the read a student holds still on (the shot is taken, or on
 * the General tab waits for the shutter), and a frame with no text in it (the scanner put down
 * or pointed away). Text that appears or changes reads at `LIVE_READ_INTERVAL_MS` again at
 * the next read (at `LOW_POWER_READ_INTERVAL_MS` while the phone saves power).
 */
export const STEADY_READ_INTERVAL_MS = 500;
export const EMPTY_READ_INTERVAL_MS = 750;
/**
 * Never faster while the phone saves power (Low Power Mode, Battery Saver), even as the text
 * changes. Three equal reads still settle it, the first at once: in about a second instead of
 * 0.3 s, and auto-capture takes the shot about 1.6 s in instead of 0.9 s.
 */
export const LOW_POWER_READ_INTERVAL_MS = STEADY_READ_INTERVAL_MS;
/** Steady this long first: past the auto-capture hold, so the shot never waits on it. */
export const STEADY_SLOWDOWN_AFTER_MS = 4 * AUTO_CAPTURE_HOLD_MS;
export const EMPTY_SLOWDOWN_AFTER_MS = 5000;

/** Since when the reading held still and since when it found no text (ms), each if it does. */
export type ReadPace = { steadySince: number | null; emptySince: number | null };

export const FRESH_READ_PACE: ReadPace = { steadySince: null, emptySince: null };

/** The interval to the first read, when the scanner starts (again). */
export function firstReadInterval(lowPower: boolean): number {
  return lowPower ? LOW_POWER_READ_INTERVAL_MS : LIVE_READ_INTERVAL_MS;
}

/**
 * The pace after a read at ``now``: what it found (``hasText``, ``stable``: the live reading's
 * own verdicts), and the interval to the next read. A changed reading is not stable, so it
 * starts the steady clock over. While the phone saves power (``lowPower``) it is never under
 * `LOW_POWER_READ_INTERVAL_MS`.
 */
export function nextReadPace(
  pace: ReadPace,
  read: { hasText: boolean; stable: boolean },
  now: number,
  lowPower = false,
): { pace: ReadPace; intervalMs: number } {
  const next: ReadPace = {
    steadySince: read.stable ? (pace.steadySince ?? now) : null,
    emptySince: read.hasText ? null : (pace.emptySince ?? now),
  };
  let intervalMs = firstReadInterval(lowPower);
  if (next.steadySince !== null && now - next.steadySince >= STEADY_SLOWDOWN_AFTER_MS) {
    intervalMs = STEADY_READ_INTERVAL_MS;
  } else if (next.emptySince !== null && now - next.emptySince >= EMPTY_SLOWDOWN_AFTER_MS) {
    intervalMs = EMPTY_READ_INTERVAL_MS;
  }
  return { pace: next, intervalMs };
}

/** Whether a frame arriving at ``now`` (ms) is read; the last read was at ``lastReadAt``. */
export function shouldReadFrame(lastReadAt: number, now: number, intervalMs: number): boolean {
  "worklet";
  return now - lastReadAt >= intervalMs || now < lastReadAt;
}
