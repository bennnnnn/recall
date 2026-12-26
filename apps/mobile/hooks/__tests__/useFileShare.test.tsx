/**
 * A Share button's spinner follows the share guard: when the watchdog lets go of a share that
 * never ends (iOS presenting no sheet), the button stops spinning too.
 */
import { act, renderHook } from "@testing-library/react-native";

import { useFileShare } from "@/hooks/useFileShare";
import { resetShareGuard, shareLocalFile } from "@/lib/share/file";
import { reportRecoverableWarning } from "@/lib/reportRecoverableError";
import { Share } from "react-native";

jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/lib/reportRecoverableError", () => ({ reportRecoverableWarning: jest.fn() }));

afterEach(() => {
  resetShareGuard();
  jest.useRealTimers();
});

it("stops spinning when the watchdog lets go of a share that never ends", async () => {
  jest.useFakeTimers();
  const { result } = await renderHook(() => useFileShare());
  let pending: Promise<void> | undefined;
  await act(async () => {
    pending = result.current.share(() => new Promise<void>(() => {}));
  });
  expect(result.current.sharing).toBe(true);
  await act(async () => {
    jest.advanceTimersByTime(180_000);
    await pending;
  });
  expect(result.current.sharing).toBe(false);
});

it("keeps the running share's spinner when a second press is refused", async () => {
  const { result } = await renderHook(() => useFileShare());
  let finish: () => void = () => {};
  let first: Promise<void> | undefined;
  await act(async () => {
    first = result.current.share(() => new Promise<void>((resolve) => { finish = resolve; }));
  });
  await act(async () => {
    await result.current.share(async () => {});
  });
  expect(result.current.sharing).toBe(true);
  await act(async () => {
    finish();
    await first;
  });
  expect(result.current.sharing).toBe(false);
});

it("stops spinning when the share ends", async () => {
  const { result } = await renderHook(() => useFileShare());
  await act(async () => {
    await result.current.share(async () => {});
  });
  expect(result.current.sharing).toBe(false);
});

it("stops spinning when the sheet opens, and still refuses a second share until it closes", async () => {
  let close: () => void = () => {};
  const sheet = jest.spyOn(Share, "share").mockImplementation(
    () => new Promise((resolve) => { close = () => resolve({ action: "dismissedAction", activityType: undefined }); }),
  );
  const { result } = await renderHook(() => useFileShare());
  let download: () => void = () => {};
  let first: Promise<void> | undefined;
  await act(async () => {
    first = result.current.share(async (onSheet) => {
      await new Promise<void>((resolve) => { download = resolve; });
      await shareLocalFile("file:///cache/a.pdf", { title: "a.pdf", onSheet });
    });
  });
  expect(result.current.sharing).toBe(true);
  await act(async () => download());
  expect(sheet).toHaveBeenCalledTimes(1);
  expect(result.current.sharing).toBe(false);

  jest.mocked(reportRecoverableWarning).mockClear();
  const second = jest.fn(async () => {});
  await act(async () => { await result.current.share(second); });
  expect(second).not.toHaveBeenCalled();
  expect(reportRecoverableWarning).toHaveBeenCalledTimes(1);

  await act(async () => { close(); await first; });
  await act(async () => { await result.current.share(second); });
  expect(second).toHaveBeenCalledTimes(1);
  sheet.mockRestore();
});

it("leaves another share's spinner alone when one the guard let go of opens its sheet late", async () => {
  jest.useFakeTimers();
  jest.spyOn(console, "warn").mockImplementation(() => {});
  const { result: stalled } = await renderHook(() => useFileShare());
  const { result: next } = await renderHook(() => useFileShare());
  let late: () => void = () => {};
  await act(async () => {
    void stalled.current.share((sheetOpens) => { late = sheetOpens; return new Promise(() => {}); });
  });
  await act(async () => { jest.advanceTimersByTime(180_000); });
  await act(async () => { void next.current.share(() => new Promise(() => {})); });
  await act(async () => late());
  expect(next.current.sharing).toBe(true);
  resetShareGuard();
  jest.useRealTimers();
});
