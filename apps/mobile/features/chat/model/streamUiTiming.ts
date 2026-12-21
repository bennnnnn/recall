import { isLowPower } from "@/lib/power/lowPower";

/**
 * Shared cadence for stream-time UI work (markdown parse, assistant fence
 * derive). Draft still coalesces on rAF (~60fps); these consumers flush at
 * ~30fps so text appears fluidly without running heavy strip/parse every frame,
 * and at ~15fps while the phone saves power (Low Power Mode, Battery Saver):
 * each flush lays the reply's markdown out again.
 */
export const STREAM_UI_INTERVAL_MS = 32;
export const LOW_POWER_STREAM_UI_INTERVAL_MS = 64;

/** The cadence now: read at each flush, so a change of power mode applies at the next. */
export function streamUiInterval(): number {
  return isLowPower() ? LOW_POWER_STREAM_UI_INTERVAL_MS : STREAM_UI_INTERVAL_MS;
}

/** Remaining wait for a throttle flush; 0 means flush now. */
export function nextStreamUiFlushDelay(
  elapsedMs: number,
  intervalMs: number = STREAM_UI_INTERVAL_MS,
): number {
  return Math.max(0, intervalMs - elapsedMs);
}
