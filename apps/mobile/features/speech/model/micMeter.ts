import { reportFailure } from "@/lib/sentry";

/** A slow native getStats must not stack up work, or report into a later take. */
export function startMicMeter(
  interval: number,
  read: () => Promise<number | null>,
  listener: () => ((level: number | null) => void) | null,
) {
  let measuring = false;
  let reported = false;
  return setInterval(async () => {
    if (measuring) return;
    const report = listener();
    if (!report) return;
    measuring = true;
    try {
      report(await read());
    } catch (error) {
      // Report once per meter, even when the native bridge fails on every tick.
      if (!reported) reportFailure("live_talk", error);
      reported = true;
    } finally {
      measuring = false;
    }
  }, interval);
}
