import { act, renderHook } from "@testing-library/react-native";

import { useScannerCamera } from "@/features/scanner/hooks/useScannerCamera";
import { CAMERA_START_TIMEOUT_MS } from "@/features/scanner/model/cameraStatus";

describe("useScannerCamera", () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it("is not ready again after it was stopped until it says it runs", async () => {
    const hook = await renderHook(({ live }: { live: boolean }) => useScannerCamera({ live }), {
      initialProps: { live: true },
    });
    await act(async () => {
      hook.result.current.onReady();
    });
    expect(hook.result.current.status.kind).toBe("ready");
    // A still on the crop screen stops the camera; Retake asks it to run again.
    await hook.rerender({ live: false });
    expect(hook.result.current.status.kind).toBe("starting");
    await hook.rerender({ live: true });
    expect(hook.result.current.status.kind).toBe("starting");
    await act(async () => {
      hook.result.current.onReady();
    });
    expect(hook.result.current.status.kind).toBe("ready");
  });

  it("calls a restarted camera that never runs unavailable", async () => {
    const hook = await renderHook(({ live }: { live: boolean }) => useScannerCamera({ live }), {
      initialProps: { live: true },
    });
    await act(async () => {
      hook.result.current.onReady();
    });
    await hook.rerender({ live: false });
    await hook.rerender({ live: true });
    await act(async () => {
      jest.advanceTimersByTime(CAMERA_START_TIMEOUT_MS);
    });
    expect(hook.result.current.status).toEqual({ kind: "unavailable", reason: "timeout" });
  });

  it("keeps a camera this build lacks unavailable through a stop", async () => {
    const hook = await renderHook(({ live }: { live: boolean }) => useScannerCamera({ live }), {
      initialProps: { live: true },
    });
    await act(async () => {
      hook.result.current.onUnavailable();
    });
    await hook.rerender({ live: false });
    await hook.rerender({ live: true });
    expect(hook.result.current.status).toEqual({ kind: "unavailable", reason: "missing" });
  });
});
