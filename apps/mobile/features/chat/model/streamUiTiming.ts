/**
 * Shared cadence for stream-time UI work (markdown parse, assistant fence
 * derive). Draft still coalesces on rAF (~60fps); these consumers flush at
 * ~30fps so text appears fluidly without running heavy strip/parse every frame,
 * and at ~15fps while the phone saves power (Low Power Mode, Battery Saver):
 * each flush lays the reply's markdown out again.
 */
export const STREAM_UI_INTERVAL_MS = 32;
export const LOW_POWER_STREAM_UI_INTERVAL_MS = 64;

/**
 * The cadence for the phone's power mode now (`isLowPower()`, read by the caller at each
 * flush, so a change applies at the next). Pure, as the scanner's `nextReadPace` is.
 */
export function streamUiInterval(lowPower: boolean): number {
  return lowPower ? LOW_POWER_STREAM_UI_INTERVAL_MS : STREAM_UI_INTERVAL_MS;
}

/** Remaining wait for a throttle flush; 0 means flush now. */
export function nextStreamUiFlushDelay(
  elapsedMs: number,
  intervalMs: number = STREAM_UI_INTERVAL_MS,
): number {
  return Math.max(0, intervalMs - elapsedMs);
}
