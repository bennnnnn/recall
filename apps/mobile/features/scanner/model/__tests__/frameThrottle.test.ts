import { AUTO_CAPTURE_HOLD_MS } from "@/features/scanner/model/autoCapture";
import {
  EMPTY_READ_INTERVAL_MS,
  EMPTY_SLOWDOWN_AFTER_MS,
  FRESH_READ_PACE,
  firstReadInterval,
  LIVE_READ_INTERVAL_MS,
  LOW_POWER_READ_INTERVAL_MS,
  nextReadPace,
  type ReadPace,
  shouldReadFrame,
  STEADY_READ_INTERVAL_MS,
  STEADY_SLOWDOWN_AFTER_MS,
} from "@/features/scanner/model/frameThrottle";

describe("shouldReadFrame", () => {
  it("reads the first frame, then one per interval", () => {
    expect(shouldReadFrame(0, 1_000, LIVE_READ_INTERVAL_MS)).toBe(true);
    expect(shouldReadFrame(1_000, 1_033, LIVE_READ_INTERVAL_MS)).toBe(false);
    expect(shouldReadFrame(1_000, 1_149, LIVE_READ_INTERVAL_MS)).toBe(false);
    expect(shouldReadFrame(1_000, 1_150, LIVE_READ_INTERVAL_MS)).toBe(true);
  });

  it("at 30 fps reads about one frame in five", () => {
    let lastReadAt = 0;
    let reads = 0;
    for (let frame = 0; frame < 30; frame += 1) {
      const now = 10_000 + Math.round((frame * 1000) / 30);
      if (shouldReadFrame(lastReadAt, now, LIVE_READ_INTERVAL_MS)) {
        lastReadAt = now;
        reads += 1;
      }
    }
    expect(reads).toBeGreaterThanOrEqual(6);
    expect(reads).toBeLessThanOrEqual(7);
  });

  it("reads again when the clock went back, instead of stalling", () => {
    expect(shouldReadFrame(5_000, 4_000, LIVE_READ_INTERVAL_MS)).toBe(true);
  });
});

describe("nextReadPace", () => {
  const steady = { hasText: true, stable: true };
  const settling = { hasText: true, stable: false };
  const empty = { hasText: false, stable: false };

  /** The interval after each read, the reads at ``times`` (ms) finding ``reads[i]``. */
  function intervals(reads: { hasText: boolean; stable: boolean }[], times: number[]): number[] {
    let pace: ReadPace = FRESH_READ_PACE;
    return reads.map((read, i) => {
      const next = nextReadPace(pace, read, times[i]!);
      pace = next.pace;
      return next.intervalMs;
    });
  }

  it("reads at full pace while text is found and settles", () => {
    expect(intervals([settling, settling, steady], [0, 150, 300])).toEqual([150, 150, 150]);
  });

  it("slows once the reading has held still, only after the auto-capture hold", () => {
    expect(STEADY_SLOWDOWN_AFTER_MS).toBeGreaterThan(AUTO_CAPTURE_HOLD_MS);
    const start = 1_000;
    expect(intervals([steady, steady], [start, start + STEADY_SLOWDOWN_AFTER_MS - 1])).toEqual([150, 150]);
    expect(intervals([steady, steady], [start, start + STEADY_SLOWDOWN_AFTER_MS])).toEqual([150, STEADY_READ_INTERVAL_MS]);
  });

  it("slows after a while with no text", () => {
    const start = 1_000;
    expect(intervals([empty, empty], [start, start + EMPTY_SLOWDOWN_AFTER_MS - 1])).toEqual([150, 150]);
    expect(intervals([empty, empty], [start, start + EMPTY_SLOWDOWN_AFTER_MS])).toEqual([150, EMPTY_READ_INTERVAL_MS]);
  });

  it("goes back to full pace at once when text appears or the reading changes", () => {
    const late = 1_000 + EMPTY_SLOWDOWN_AFTER_MS + STEADY_SLOWDOWN_AFTER_MS;
    expect(intervals([empty, empty, settling], [1_000, late, late + 750])).toEqual([150, EMPTY_READ_INTERVAL_MS, 150]);
    expect(intervals([steady, steady, settling, steady], [1_000, late, late + 500, late + 650]))
      .toEqual([150, STEADY_READ_INTERVAL_MS, 150, 150]);
  });

  it("keeps when the reading first held still and first found nothing", () => {
    const after = nextReadPace({ steadySince: 10, emptySince: null }, steady, 50).pace;
    expect(after).toEqual({ steadySince: 10, emptySince: null });
    expect(nextReadPace({ steadySince: null, emptySince: 20 }, empty, 60).pace).toEqual({ steadySince: null, emptySince: 20 });
    expect(nextReadPace(FRESH_READ_PACE, empty, 70).pace).toEqual({ steadySince: null, emptySince: 70 });
    expect(nextReadPace(FRESH_READ_PACE, steady, 80).pace).toEqual({ steadySince: 80, emptySince: null });
  });

  it("never reads slower than once in under a second", () => {
    expect(Math.max(STEADY_READ_INTERVAL_MS, EMPTY_READ_INTERVAL_MS)).toBeLessThan(1_000);
    expect(LIVE_READ_INTERVAL_MS).toBe(150);
  });
});

// Low Power Mode or Battery Saver: never faster than the slow pace, even as the text changes.
describe("while the phone saves power", () => {
  it("starts at the slow pace and stays there while the reading changes", () => {
    expect(firstReadInterval(true)).toBe(LOW_POWER_READ_INTERVAL_MS);
    expect(firstReadInterval(false)).toBe(LIVE_READ_INTERVAL_MS);
    expect(LOW_POWER_READ_INTERVAL_MS).toBeGreaterThan(LIVE_READ_INTERVAL_MS);
    const changing = nextReadPace(FRESH_READ_PACE, { hasText: true, stable: false }, 1_000, true);
    expect(changing.intervalMs).toBe(LOW_POWER_READ_INTERVAL_MS);
    expect(nextReadPace(FRESH_READ_PACE, { hasText: true, stable: false }, 1_000).intervalMs).toBe(LIVE_READ_INTERVAL_MS);
  });

  it("still slows further with no text in view", () => {
    const first = nextReadPace(FRESH_READ_PACE, { hasText: false, stable: false }, 1_000, true);
    const later = nextReadPace(first.pace, { hasText: false, stable: false }, 1_000 + EMPTY_SLOWDOWN_AFTER_MS, true);
    expect(later.intervalMs).toBe(EMPTY_READ_INTERVAL_MS);
  });
});
