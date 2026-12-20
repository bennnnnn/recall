/** A slow native getStats must not stack up work, or report into a later take. */
export function startMicMeter(
  interval: number,
  read: () => Promise<number | null>,
  listener: () => ((level: number | null) => void) | null,
) {
  let measuring = false;
  return setInterval(async () => {
    if (measuring) return;
    const report = listener();
    if (!report) return;
    measuring = true;
    try {
      report(await read());
    } catch {
      // Sampling is optional. The next tick may succeed.
    } finally {
      measuring = false;
    }
  }, interval);
}
