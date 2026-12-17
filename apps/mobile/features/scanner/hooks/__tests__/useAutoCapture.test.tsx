import { act, renderHook } from "@testing-library/react-native";

import { useAutoCapture } from "@/features/scanner/hooks/useAutoCapture";
import { AUTO_CAPTURE_HOLD_MS } from "@/features/scanner/model/autoCapture";

type Props = { enabled: boolean; steadyText: string | null; resetKey: string };

async function setup(initial: Partial<Props> = {}, held = () => false) {
  const capture = jest.fn();
  const hook = await renderHook((props: Props) => useAutoCapture({ ...props, held, capture }), {
    initialProps: { enabled: true, steadyText: null, resetKey: "open:math", ...initial },
  });
  return { capture, hook };
}

describe("useAutoCapture", () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it("takes the shot once a steady read has held", async () => {
    const { capture, hook } = await setup();
    expect(hook.result.current.counting).toBe(false);
    await hook.rerender({ enabled: true, steadyText: "2x + 3 = 7", resetKey: "open:math" });
    expect(hook.result.current.counting).toBe(true);
    await act(async () => {
      jest.advanceTimersByTime(AUTO_CAPTURE_HOLD_MS - 1);
    });
    expect(capture).not.toHaveBeenCalled();
    await act(async () => {
      jest.advanceTimersByTime(1);
    });
    expect(capture).toHaveBeenCalledTimes(1);
    // The text it took is not taken again by itself.
    expect(hook.result.current.counting).toBe(false);
  });

  it("stops waiting when the read is lost or the shot is not allowed", async () => {
    const { capture, hook } = await setup({ steadyText: "2x + 3 = 7" });
    await act(async () => {
      jest.advanceTimersByTime(AUTO_CAPTURE_HOLD_MS / 2);
    });
    await hook.rerender({ enabled: true, steadyText: null, resetKey: "open:math" });
    await act(async () => {
      jest.advanceTimersByTime(AUTO_CAPTURE_HOLD_MS);
    });
    await hook.rerender({ enabled: false, steadyText: "2x + 3 = 7", resetKey: "open:math" });
    await act(async () => {
      jest.advanceTimersByTime(AUTO_CAPTURE_HOLD_MS * 2);
    });
    expect(capture).not.toHaveBeenCalled();
  });

  it("waits while a finger is on the frame", async () => {
    let finger = true;
    const { capture } = await setup({ steadyText: "2x + 3 = 7" }, () => finger);
    await act(async () => {
      jest.advanceTimersByTime(AUTO_CAPTURE_HOLD_MS * 3);
    });
    expect(capture).not.toHaveBeenCalled();
    finger = false;
    await act(async () => {
      jest.advanceTimersByTime(AUTO_CAPTURE_HOLD_MS);
    });
    expect(capture).toHaveBeenCalledTimes(1);
  });

  it("does not retake the problem the shutter took, but takes another one", async () => {
    const { capture, hook } = await setup({ enabled: false, steadyText: "2x + 3 = 7" });
    await act(async () => {
      hook.result.current.shoot();
    });
    expect(capture).toHaveBeenCalledTimes(1);
    // Back on the live camera after Retake, still on the same problem.
    await hook.rerender({ enabled: true, steadyText: "2x + 3 = 7", resetKey: "open:math" });
    await act(async () => {
      jest.advanceTimersByTime(AUTO_CAPTURE_HOLD_MS * 2);
    });
    expect(capture).toHaveBeenCalledTimes(1);
    await hook.rerender({ enabled: true, steadyText: "x^2 - 5x + 6 = 0", resetKey: "open:math" });
    await act(async () => {
      jest.advanceTimersByTime(AUTO_CAPTURE_HOLD_MS);
    });
    expect(capture).toHaveBeenCalledTimes(2);
  });

  it("takes the same problem again once the scanner opens again or the tab changes", async () => {
    const { capture, hook } = await setup({ steadyText: "2x + 3 = 7" });
    await act(async () => {
      jest.advanceTimersByTime(AUTO_CAPTURE_HOLD_MS);
    });
    expect(capture).toHaveBeenCalledTimes(1);
    await hook.rerender({ enabled: true, steadyText: "2x + 3 = 7", resetKey: "open:physics" });
    await act(async () => {
      jest.advanceTimersByTime(AUTO_CAPTURE_HOLD_MS);
    });
    expect(capture).toHaveBeenCalledTimes(2);
  });

  // Review of #3105: a shutter shot before any steady read still keeps its problem from
  // being taken again by itself after Retake.
  it("does not retake a problem the shutter took before the frame read it", async () => {
    const { capture, hook } = await setup({ steadyText: null });
    await act(async () => {
      hook.result.current.shoot();
    });
    expect(capture).toHaveBeenCalledTimes(1);
    await hook.rerender({ enabled: false, steadyText: null, resetKey: "open:math" });
    // Back on the live camera after Retake: the same problem reads steady.
    await hook.rerender({ enabled: true, steadyText: "2x + 3 = 7", resetKey: "open:math" });
    expect(hook.result.current.counting).toBe(false);
    await act(async () => {
      jest.advanceTimersByTime(AUTO_CAPTURE_HOLD_MS * 2);
    });
    expect(capture).toHaveBeenCalledTimes(1);
    await hook.rerender({ enabled: true, steadyText: "x^2 - 5x + 6 = 0", resetKey: "open:math" });
    await act(async () => {
      jest.advanceTimersByTime(AUTO_CAPTURE_HOLD_MS);
    });
    expect(capture).toHaveBeenCalledTimes(2);
  });
});
