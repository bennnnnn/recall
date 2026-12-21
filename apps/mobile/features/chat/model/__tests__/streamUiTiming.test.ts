import {
  LOW_POWER_STREAM_UI_INTERVAL_MS,
  nextStreamUiFlushDelay,
  STREAM_UI_INTERVAL_MS,
  streamUiInterval,
} from "@/features/chat/model/streamUiTiming";

describe("nextStreamUiFlushDelay", () => {
  it("flushes immediately when enough time has elapsed", () => {
    expect(nextStreamUiFlushDelay(STREAM_UI_INTERVAL_MS)).toBe(0);
    expect(nextStreamUiFlushDelay(STREAM_UI_INTERVAL_MS + 10)).toBe(0);
  });

  it("returns the remaining wait when still inside the interval", () => {
    expect(nextStreamUiFlushDelay(0)).toBe(STREAM_UI_INTERVAL_MS);
    expect(nextStreamUiFlushDelay(20)).toBe(STREAM_UI_INTERVAL_MS - 20);
  });
});

describe("streamUiInterval", () => {
  it("is the ~30fps cadence, and half that while the phone saves power", () => {
    expect(streamUiInterval(false)).toBe(STREAM_UI_INTERVAL_MS);
    expect(streamUiInterval(true)).toBe(LOW_POWER_STREAM_UI_INTERVAL_MS);
    expect(LOW_POWER_STREAM_UI_INTERVAL_MS).toBe(2 * STREAM_UI_INTERVAL_MS);
  });
});
