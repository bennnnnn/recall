import { act, renderHook } from "@testing-library/react-native";

import { useReadPace } from "@/features/scanner/hooks/useReadPace";
import {
  EMPTY_READ_INTERVAL_MS,
  EMPTY_SLOWDOWN_AFTER_MS,
  LIVE_READ_INTERVAL_MS,
  LOW_POWER_READ_INTERVAL_MS,
  STEADY_READ_INTERVAL_MS,
  STEADY_SLOWDOWN_AFTER_MS,
} from "@/features/scanner/model/frameThrottle";

// The camera thread's shared value, as a plain box: what the worklet would read.
jest.mock("react-native-worklets", () => ({
  createSynchronizable: <T,>(initial: T) => {
    let value = initial;
    return { getDirty: () => value, getBlocking: () => value, setBlocking: (next: T) => { value = next; } };
  },
}));

let mockLowPower = false;
jest.mock("@/lib/power/lowPower", () => ({ isLowPower: () => mockLowPower }));

type Props = { readEpoch: number; active: boolean };

async function setup() {
  return renderHook((props: Props) => useReadPace(props.readEpoch, props.active), {
    initialProps: { readEpoch: 0, active: true },
  });
}

let clock = 10_000;
beforeEach(() => {
  clock = 10_000;
  mockLowPower = false;
  jest.spyOn(Date, "now").mockImplementation(() => clock);
});
afterEach(() => jest.restoreAllMocks());

const later = (ms: number) => { clock += ms; };

describe("useReadPace", () => {
  it("reads at the slow pace while the phone saves power, from the start and as text changes", async () => {
    mockLowPower = true;
    const hook = await setup();
    const { readInterval, notePace } = hook.result.current;
    expect(readInterval.getDirty()).toBe(LOW_POWER_READ_INTERVAL_MS);
    await act(() => notePace(true, false));
    expect(readInterval.getDirty()).toBe(LOW_POWER_READ_INTERVAL_MS);
    // Power to spare again: the next read is back at full pace, and so is a fresh start.
    mockLowPower = false;
    await act(() => notePace(true, false));
    expect(readInterval.getDirty()).toBe(LIVE_READ_INTERVAL_MS);
    mockLowPower = true;
    await act(() => hook.rerender({ readEpoch: 1, active: true }));
    expect(readInterval.getDirty()).toBe(LOW_POWER_READ_INTERVAL_MS);
  });

  it("reads at full pace, slows once the reading holds still, and is back at full pace when it changes", async () => {
    const hook = await setup();
    const { readInterval, notePace } = hook.result.current;
    expect(readInterval.getDirty()).toBe(LIVE_READ_INTERVAL_MS);
    await act(() => notePace(true, true));
    expect(readInterval.getDirty()).toBe(LIVE_READ_INTERVAL_MS);
    later(STEADY_SLOWDOWN_AFTER_MS);
    await act(() => notePace(true, true));
    expect(readInterval.getDirty()).toBe(STEADY_READ_INTERVAL_MS);
    await act(() => notePace(true, false));
    expect(readInterval.getDirty()).toBe(LIVE_READ_INTERVAL_MS);
  });

  it("slows with no text in view and is back at full pace when text appears", async () => {
    const hook = await setup();
    const { readInterval, notePace } = hook.result.current;
    await act(() => notePace(false, false));
    later(EMPTY_SLOWDOWN_AFTER_MS);
    await act(() => notePace(false, false));
    expect(readInterval.getDirty()).toBe(EMPTY_READ_INTERVAL_MS);
    await act(() => notePace(true, false));
    expect(readInterval.getDirty()).toBe(LIVE_READ_INTERVAL_MS);
  });

  it("starts again at full pace when the scanner's reading starts over or it comes back", async () => {
    const hook = await setup();
    const { readInterval, notePace } = hook.result.current;
    const slowDown = async () => {
      await act(() => notePace(true, true));
      later(STEADY_SLOWDOWN_AFTER_MS);
      await act(() => notePace(true, true));
      expect(readInterval.getDirty()).toBe(STEADY_READ_INTERVAL_MS);
    };
    await slowDown();
    await hook.rerender({ readEpoch: 1, active: true });
    expect(readInterval.getDirty()).toBe(LIVE_READ_INTERVAL_MS);
    // The steady clock started over too: one steady read is not yet the slow pace.
    await act(() => notePace(true, true));
    expect(readInterval.getDirty()).toBe(LIVE_READ_INTERVAL_MS);

    later(STEADY_SLOWDOWN_AFTER_MS);
    await act(() => notePace(true, true));
    await hook.rerender({ readEpoch: 1, active: false });
    expect(readInterval.getDirty()).toBe(LIVE_READ_INTERVAL_MS);
    expect(hook.result.current.readInterval).toBe(readInterval);
  });
});
