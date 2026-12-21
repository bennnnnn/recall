import {
  LOW_POWER_STREAM_UI_INTERVAL_MS,
  nextStreamUiFlushDelay,
  STREAM_UI_INTERVAL_MS,
  streamUiInterval,
} from "@/features/chat/model/streamUiTiming";

let mockLowPower = false;
jest.mock("@/lib/power/lowPower", () => ({ isLowPower: () => mockLowPower }));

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
  afterEach(() => {
    mockLowPower = false;
  });

  it("is the ~30fps cadence, and half that while the phone saves power", () => {
    expect(streamUiInterval()).toBe(STREAM_UI_INTERVAL_MS);
    mockLowPower = true;
    expect(streamUiInterval()).toBe(LOW_POWER_STREAM_UI_INTERVAL_MS);
    expect(LOW_POWER_STREAM_UI_INTERVAL_MS).toBe(2 * STREAM_UI_INTERVAL_MS);
  });
});
