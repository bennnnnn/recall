import { act, renderHook } from "@testing-library/react-native";

import { useFocusedList } from "@/features/account/hooks/useFocusedList";
import { ApiRequestError } from "@/lib/api/errorBody";
import { serverUnreachableError } from "@/lib/api/deadline";
import { reportDisconnected, reportReconnected } from "@/lib/network/reconnectRefresh";

jest.mock("expo-router", () => {
  const { useEffect } = jest.requireActual<typeof import("react")>("react");
  return { useFocusEffect: (effect: () => void | (() => void)) => useEffect(effect, [effect]) };
});

const mockAppState: ((state: string, returned: boolean) => void)[] = [];
jest.mock("@/lib/foregroundRefresh", () => ({
  onAppStateChange: (listener: (state: string, returned: boolean) => void) => {
    mockAppState.push(listener);
    return () => { mockAppState.splice(mockAppState.indexOf(listener), 1); };
  },
}));
const appGoes = (state: string, returned = false) => act(async () => { mockAppState.forEach((listener) => listener(state, returned)); });

const read = jest.fn(async () => ["row"]);

/** The API back, then the longest wait. */
const apiBack = () => act(async () => {
  reportReconnected();
  await jest.advanceTimersByTimeAsync(10_000);
});

beforeEach(() => {
  jest.useFakeTimers();
  read.mockClear();
});
afterEach(() => jest.useRealTimers());

it("reads again once the API is back after a read before the connection was lost, not after one since", async () => {
  await renderHook(() => useFocusedList("token", read));
  await act(async () => {});
  expect(read).toHaveBeenCalledTimes(1);
  jest.advanceTimersByTime(1000);
  reportDisconnected();
  await apiBack();
  expect(read).toHaveBeenCalledTimes(2);

  // That read landed since the connection was lost the first time; not since the second.
  await apiBack();
  expect(read).toHaveBeenCalledTimes(2);
  jest.advanceTimersByTime(1000);
  reportDisconnected();
  await apiBack();
  expect(read).toHaveBeenCalledTimes(3);
});

it("goes by the cache's time for a list it reads through a cache", async () => {
  let cachedAt: number | undefined = Date.now();
  await renderHook(() => useFocusedList("token", read, () => cachedAt));
  await act(async () => {});
  jest.advanceTimersByTime(1000);
  reportDisconnected();
  // The focus read came from the cache, fetched before the connection was lost.
  await apiBack();
  expect(read).toHaveBeenCalledTimes(2);
  cachedAt = Date.now();
  await apiBack();
  expect(read).toHaveBeenCalledTimes(2);
});

/** A read the test answers when it chooses. */
function heldRead<T>() {
  const answers: ((rows: T[]) => void)[] = [];
  const hold = jest.fn(() => new Promise<T[]>((resolve) => { answers.push(resolve); }));
  return { hold, answer: (n: number, rows: T[]) => answers[n](rows) };
}

// A slow earlier read landed after a newer one and after a device was signed out: the device
// came back on the list (auth review, 2026-12-21). Only the newest read lands.
it("keeps a slow earlier read from replacing a newer one", async () => {
  const { hold, answer } = heldRead<string>();
  const { result } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { void result.current.load(); });
  await act(async () => { answer(1, ["phone"]); });
  expect(result.current.items).toEqual(["phone"]);
  await act(async () => { answer(0, ["phone", "tablet"]); });
  expect(result.current.items).toEqual(["phone"]);
  expect(result.current.loading).toBe(false);
});

it("keeps a read still on its way from undoing a change the page made", async () => {
  const { hold, answer } = heldRead<string>();
  const { result } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { answer(0, ["phone", "tablet"]); });
  await act(async () => { void result.current.load(); });
  // The tablet was signed out while the read was on its way.
  await act(async () => { result.current.setItems((rows) => rows.filter((row) => row !== "tablet")); });
  await act(async () => { answer(1, ["phone", "tablet"]); });
  expect(result.current.items).toEqual(["phone"]);
  // The read it outdated is made again, from after the change: a laptop signed in meanwhile
  // is not lost with it (review of #3197).
  expect(hold).toHaveBeenCalledTimes(3);
  await act(async () => { answer(2, ["phone", "laptop"]); });
  expect(result.current.items).toEqual(["phone", "laptop"]);
  expect(result.current.loading).toBe(false);
});

// Delete all worked while a focus read was on its way: the page is the empty list at once. The
// read made again shows no loading, and its failure no full-page error (review of #3197).
it("shows an emptied list at once while it reads again, and keeps that read's failure off the page", async () => {
  const fail: ((error: Error) => void)[] = [];
  const answers: ((rows: string[]) => void)[] = [];
  const read = jest.fn()
    .mockImplementationOnce(() => new Promise<string[]>((resolve) => { answers.push(resolve); }))
    .mockImplementationOnce(() => new Promise<string[]>((resolve) => { answers.push(resolve); }))
    .mockImplementation(() => new Promise<string[]>((_, reject) => { fail.push(reject); }));
  const { result } = await renderHook(() => useFocusedList("token", read));
  await act(async () => { answers[0](["link-a", "link-b"]); });
  await act(async () => { void result.current.load(); });
  await act(async () => { result.current.setItems([]); });
  expect(read).toHaveBeenCalledTimes(3);
  expect(result.current.loading).toBe(false);
  expect(result.current.items).toEqual([]);
  await act(async () => { fail[0](new Error("offline")); });
  expect(result.current.loadError).toBe(false);
  expect(result.current.loading).toBe(false);
});

it("reads nothing again after a change made with no read on its way", async () => {
  const { hold, answer } = heldRead<string>();
  const { result } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { answer(0, ["phone", "tablet"]); });
  await act(async () => { result.current.setItems(["phone"]); });
  expect(hold).toHaveBeenCalledTimes(1);
});

// Leaving and coming back offline: the line under rows shown used to go for the whole read,
// the rows jumping up and down again (review of #3197).
it("keeps a failure line over rows shown until a read lands", async () => {
  const { hold, answer } = heldRead<string>();
  const { result } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { answer(0, ["phone"]); });
  hold.mockImplementationOnce(() => Promise.reject(new Error("offline")));
  await act(async () => { await result.current.load(); });
  expect(result.current.loadError).toBe(true);
  await act(async () => { void result.current.load(); });
  expect(result.current.loadError).toBe(true);
  await act(async () => { answer(1, ["phone", "tablet"]); });
  expect(result.current.loadError).toBe(false);
});

it("shows an emptied list as empty, not as the failure a read over its rows left", async () => {
  const { hold, answer } = heldRead<string>();
  const { result } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { answer(0, ["phone"]); });
  hold.mockImplementationOnce(() => Promise.reject(new Error("offline")));
  await act(async () => { await result.current.load(); });
  expect(result.current.loadError).toBe(true);
  await act(async () => { result.current.setItems((rows) => rows.filter((row) => row !== "phone")); });
  expect(result.current.items).toEqual([]);
  expect(result.current.loadError).toBe(false);
});

// Only the newest read lands: an older one failing, or answering first, changes nothing.
it("keeps an older read that fails after a newer one landed from showing a failure", async () => {
  const fail: ((error: Error) => void)[] = [];
  const answers: ((rows: string[]) => void)[] = [];
  const read = jest.fn()
    .mockImplementationOnce(() => new Promise<string[]>((_, reject) => { fail.push(reject); }))
    .mockImplementation(() => new Promise<string[]>((resolve) => { answers.push(resolve); }));
  const { result } = await renderHook(() => useFocusedList("token", read));
  await act(async () => { void result.current.load(); });
  await act(async () => { answers[0](["phone"]); });
  await act(async () => { fail[0](new Error("offline")); });
  expect(result.current.loadError).toBe(false);
  expect(result.current.items).toEqual(["phone"]);
});

// A newer read only on its way outdates nothing: the older one's rows show while it reads, and
// its own rows replace them (review of #3197).
it("shows an older read's rows while the newer one is on its way, then the newer one's", async () => {
  const { hold, answer } = heldRead<string>();
  const { result } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { void result.current.load(); });
  await act(async () => { answer(0, ["phone"]); });
  expect(result.current.loading).toBe(true);
  expect(result.current.items).toEqual(["phone"]);
  await act(async () => { answer(1, ["phone", "tablet"]); });
  expect(result.current.items).toEqual(["phone", "tablet"]);
  expect(result.current.loading).toBe(false);
});

it("keeps the rows an older read brought when the newer read fails", async () => {
  const fail: ((error: Error) => void)[] = [];
  const answers: ((rows: string[]) => void)[] = [];
  const read = jest.fn()
    .mockImplementationOnce(() => new Promise<string[]>((resolve) => { answers.push(resolve); }))
    .mockImplementation(() => new Promise<string[]>((_, reject) => { fail.push(reject); }));
  const { result } = await renderHook(() => useFocusedList("token", read));
  await act(async () => { void result.current.load(); });
  await act(async () => { answers[0](["phone"]); });
  await act(async () => { fail[0](new Error("offline")); });
  expect(result.current.items).toEqual(["phone"]);
  expect(result.current.loadError).toBe(true);
  expect(result.current.loading).toBe(false);
});

it("lets an empty list's failure give way to its retry at once", async () => {
  const { hold } = heldRead<string>();
  hold.mockImplementationOnce(() => Promise.reject(new Error("offline")));
  const { result } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => {});
  expect(result.current.loadError).toBe(true);
  await act(async () => { void result.current.load(); });
  expect(result.current.loadError).toBe(false);
  expect(result.current.loading).toBe(true);
});

it("lets a next page join the rows without outdating the read on its way", async () => {
  const { hold, answer } = heldRead<string>();
  const { result } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { result.current.addItems((rows) => [...rows, "older"]); });
  await act(async () => { answer(0, ["newest"]); });
  expect(result.current.items).toEqual(["newest"]);
  expect(hold).toHaveBeenCalledTimes(1);
});

/** A read the test answers or refuses when it chooses. */
function settledRead<T>() {
  const settles: { resolve: (rows: T[]) => void; reject: (error: unknown) => void }[] = [];
  const hold = jest.fn(() => new Promise<T[]>((resolve, reject) => { settles.push({ resolve, reject }); }));
  return { hold, settles };
}
const GONE = new Error("gone");
const isGoneError = (error: unknown) => error === GONE;

// A list gone (the feature turned off) takes its rows; an older read answering after it must not
// put them back (review of #3197).
it("keeps a gone list empty when an older read answers after it", async () => {
  const { hold, settles } = settledRead<string>();
  const { result } = await renderHook(() => useFocusedList("token", hold, undefined, isGoneError));
  await act(async () => { settles[0]!.resolve(["link"]); });
  expect(result.current.items).toEqual(["link"]);
  await act(async () => { void result.current.load(); });
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[2]!.reject(GONE); });
  expect(result.current.items).toEqual([]);
  expect(result.current.loadFailure).toBe(GONE);
  await act(async () => { settles[1]!.resolve(["link"]); });
  expect(result.current.items).toEqual([]);
});

// A delete re-reads in the background; its gone answer must say the list is gone, not leave an
// empty list (review of #3197).
it("says a list is gone when a background read finds it so", async () => {
  const { hold, settles } = settledRead<string>();
  const { result } = await renderHook(() => useFocusedList("token", hold, undefined, isGoneError));
  await act(async () => { settles[0]!.resolve(["a", "b"]); });
  await act(async () => { void result.current.load(); });
  await act(async () => { result.current.setItems(["b"]); });
  await act(async () => { settles[1]!.reject(new Error("offline")); });
  expect(hold).toHaveBeenCalledTimes(3);
  await act(async () => { settles[2]!.reject(GONE); });
  expect(result.current.items).toEqual([]);
  expect(result.current.loadFailure).toBe(GONE);
});

// A failed read over rows while the connection is up (a 500, a 429) brought no reconnect, and the
// failure line has no button: the list stayed out of date until the page was left (review of #3197).
it.each([true, false])("preserves Retry-After across a return, refused while away %s", async (away) => {
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["row"]); });
  await act(async () => { void result.current.load(); });
  if (away) await appGoes("background");
  await act(async () => { settles[1]!.reject(new ApiRequestError(429, "slow down", 60_000)); });
  if (!away) await appGoes("background");
  await act(async () => { await jest.advanceTimersByTimeAsync(2_000); });
  await appGoes("active", true);
  await act(async () => { await jest.advanceTimersByTimeAsync(57_999); });
  expect(hold).toHaveBeenCalledTimes(2);
  await act(async () => { await jest.advanceTimersByTimeAsync(1); });
  expect(hold).toHaveBeenCalledTimes(3);
  await unmount();
});

it("keeps Retry-After across an access token rotation", async () => {
  const { hold, settles } = settledRead<string>();
  const { result, rerender, unmount } = await renderHook(
    ({ token }: { token: string }) => useFocusedList(token, hold),
    { initialProps: { token: "before" } },
  );
  await act(async () => { settles[0]!.resolve(["row"]); });
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[1]!.reject(new ApiRequestError(429, "slow down", 60_000)); });
  await act(async () => { await jest.advanceTimersByTimeAsync(2_000); });
  await rerender({ token: "after" });
  await act(async () => { await jest.advanceTimersByTimeAsync(57_999); });
  expect(hold).toHaveBeenCalledTimes(2);
  await act(async () => { await jest.advanceTimersByTimeAsync(1); });
  expect(hold).toHaveBeenCalledTimes(3);
  await unmount();
});

it("keeps the outstanding Retry-After when the API reconnects", async () => {
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["row"]); });
  await act(async () => { await jest.advanceTimersByTimeAsync(1_000); });
  reportDisconnected();
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[1]!.reject(new ApiRequestError(429, "slow down", 60_000)); });
  reportReconnected();
  await act(async () => { await jest.advanceTimersByTimeAsync(59_999); });
  expect(hold).toHaveBeenCalledTimes(2);
  await act(async () => { await jest.advanceTimersByTimeAsync(1); });
  expect(hold).toHaveBeenCalledTimes(3);
  await unmount();
});

it("respects a longer Retry-After over displayed rows", async () => {
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["row"]); });
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[1]!.reject(new ApiRequestError(429, "slow down", 60_000)); });
  await act(async () => { await jest.advanceTimersByTimeAsync(59_999); });
  expect(hold).toHaveBeenCalledTimes(2);
  await act(async () => { await jest.advanceTimersByTimeAsync(1); });
  expect(hold).toHaveBeenCalledTimes(3);
  await unmount();
});

it("reads again by itself, each wait longer, after a failed read over rows, until one lands", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0.5);
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["row"]); });
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[1]!.reject(new Error("500")); });
  expect(result.current.loadError).toBe(true);
  await act(async () => { await jest.advanceTimersByTimeAsync(5_999); });
  expect(hold).toHaveBeenCalledTimes(2);
  await act(async () => { await jest.advanceTimersByTimeAsync(1); });
  expect(hold).toHaveBeenCalledTimes(3);
  await act(async () => { settles[2]!.reject(new Error("500")); });
  await act(async () => { await jest.advanceTimersByTimeAsync(11_999); });
  expect(hold).toHaveBeenCalledTimes(3);
  await act(async () => { await jest.advanceTimersByTimeAsync(1); });
  expect(hold).toHaveBeenCalledTimes(4);
  await act(async () => { settles[3]!.resolve(["row", "new"]); });
  expect(result.current.items).toEqual(["row", "new"]);
  expect(result.current.loadError).toBe(false);
  await act(async () => { await jest.advanceTimersByTimeAsync(10 * 60_000); });
  expect(hold).toHaveBeenCalledTimes(4);
  // A read that landed starts the waits over: the next failure is read again after 6 s.
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[4]!.reject(new Error("500")); });
  await act(async () => { await jest.advanceTimersByTimeAsync(6_000); });
  expect(hold).toHaveBeenCalledTimes(6);
  await unmount();
  jest.restoreAllMocks();
});

// A change outdated a read on its way, and the page's own read again then kept failing: each
// retry was a background read, so the failure line never showed while it retried every minute
// (review of #3197). Its first failure stays quiet; its retry failing too shows.
it("shows a failure once the read a change made fails again on its retry", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0.5);
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["a", "b"]); });
  await act(async () => { void result.current.load(); });
  await act(async () => { result.current.setItems(["a"]); });
  expect(hold).toHaveBeenCalledTimes(3);
  await act(async () => { settles[1]!.resolve(["a", "b"]); });
  await act(async () => { settles[2]!.reject(new Error("500")); });
  expect(result.current.loadError).toBe(false);
  await act(async () => { await jest.advanceTimersByTimeAsync(6_000); });
  expect(hold).toHaveBeenCalledTimes(4);
  await act(async () => { settles[3]!.reject(new Error("500")); });
  expect(result.current.loadError).toBe(true);
  expect(result.current.items).toEqual(["a"]);
  await unmount();
  jest.restoreAllMocks();
});

it("stops reading again once the page is left", async () => {
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["row"]); });
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[1]!.reject(new Error("500")); });
  await unmount();
  await act(async () => { await jest.advanceTimersByTimeAsync(10 * 60_000); });
  expect(hold).toHaveBeenCalledTimes(2);
});

// Home pressed over the out-of-date line: the page keeps its focus, and the retries went on in the
// background for as long as the server failed (review of #3197).
it("reads again nothing in the background, and once on the return", async () => {
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["row"]); });
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[1]!.reject(new Error("500")); });
  await appGoes("background");
  await act(async () => { await jest.advanceTimersByTimeAsync(10 * 60_000); });
  expect(hold).toHaveBeenCalledTimes(2);
  await appGoes("active", true);
  expect(hold).toHaveBeenCalledTimes(3);
  await unmount();
});

it("reads again on the return for a read that failed in the background", async () => {
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["row"]); });
  await act(async () => { void result.current.load(); });
  await appGoes("background");
  await act(async () => { settles[1]!.reject(new Error("500")); });
  await act(async () => { await jest.advanceTimersByTimeAsync(10 * 60_000); });
  expect(hold).toHaveBeenCalledTimes(2);
  await appGoes("active", true);
  expect(hold).toHaveBeenCalledTimes(3);
  await unmount();
});

// Home, then a push that opened a chat: the page blurred in the background and saw no return. Back
// on it, a failed read must still be read again (review of #3197). A new `read` runs the focus
// effect again on the same list, as a blur and a refocus do.
it("reads again after a failure on a page it came back to after leaving it in the background", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0.5);
  const { hold, settles } = settledRead<string>();
  const before = jest.fn(async () => ["row"]);
  const { result, rerender, unmount } = await renderHook(
    ({ reader }: { reader: (token: string) => Promise<string[]> }) => useFocusedList("token", reader),
    { initialProps: { reader: before } },
  );
  await act(async () => {});
  await appGoes("background");
  await rerender({ reader: hold });
  await act(async () => { settles[0]!.resolve(["row"]); });
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[1]!.reject(new Error("500")); });
  await act(async () => { await jest.advanceTimersByTimeAsync(6_000); });
  expect(hold).toHaveBeenCalledTimes(3);
  await unmount();
  jest.restoreAllMocks();
});

// Four failures, then another screen pushed over the page and popped: the refocus read's failure
// waited a minute, not the 6 s the page's line promises (review of #3197).
it("starts the waits over at 6 s for a page it came back to", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0.5);
  const { hold, settles } = settledRead<string>();
  const { result, rerender, unmount } = await renderHook(
    ({ reader }: { reader: (token: string) => Promise<string[]> }) => useFocusedList("token", reader),
    { initialProps: { reader: (_token: string) => hold() } },
  );
  await act(async () => { settles[0]!.resolve(["row"]); });
  await act(async () => { void result.current.load(); });
  for (let n = 1; n <= 3; n += 1) {
    await act(async () => { settles[n]!.reject(new Error("500")); });
    await act(async () => { await jest.advanceTimersByTimeAsync(60_000); });
  }
  expect(hold).toHaveBeenCalledTimes(5);
  await act(async () => { settles[4]!.reject(new Error("500")); });
  // Refocused: a new read runs the focus effect again, as a blur and a refocus do.
  await rerender({ reader: (_token: string) => hold() });
  expect(hold).toHaveBeenCalledTimes(6);
  await act(async () => { settles[5]!.reject(new Error("500")); });
  await act(async () => { await jest.advanceTimersByTimeAsync(6_000); });
  expect(hold).toHaveBeenCalledTimes(7);
  await unmount();
  jest.restoreAllMocks();
});

// An empty list's failure has its own Retry, and no hidden loop under it (review of #3197).
it("reads nothing again by itself after a failure over an empty list", async () => {
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.reject(new Error("500")); });
  expect(result.current.loadError).toBe(true);
  await act(async () => { await jest.advanceTimersByTimeAsync(10 * 60_000); });
  expect(hold).toHaveBeenCalledTimes(1);
  await unmount();
});

// A reconnect read failed fast and set a retry, then the slower focus read landed: the retry
// still ran, and every failure of it another (review of #3197). A read that lands ends it.
it("stops reading again once an older read lands after the newer one failed", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0.5);
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["row"]); });
  await act(async () => { void result.current.load(); });
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[2]!.reject(new Error("500")); });
  await act(async () => { settles[1]!.resolve(["row", "new"]); });
  await act(async () => { await jest.advanceTimersByTimeAsync(10 * 60_000); });
  expect(hold).toHaveBeenCalledTimes(3);
  await unmount();
  jest.restoreAllMocks();
});

// Offline over rows: each retry only failed again, every minute, until the connection came back,
// when the reconnect read reads anyway (review of #3197).
it("leaves a read that got no answer during an outage to the connection's return", async () => {
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["row"]); });
  reportDisconnected();
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[1]!.reject(serverUnreachableError()); });
  expect(result.current.loadError).toBe(true);
  await act(async () => { await jest.advanceTimersByTimeAsync(10 * 60_000); });
  expect(hold).toHaveBeenCalledTimes(2);
  await unmount();
  reportReconnected();
});

// The outage's own read was lost (the API came back while the app was away): the return read
// nothing, and the failure line stayed over stale rows (review of #3197). The return reads it.
it("reads on the return a read the outage owed", async () => {
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["row"]); });
  reportDisconnected();
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[1]!.reject(serverUnreachableError()); });
  await appGoes("background");
  reportReconnected();
  await appGoes("active", true);
  expect(hold).toHaveBeenCalledTimes(3);
  await act(async () => { settles[2]!.resolve(["row", "new"]); });
  expect(result.current.loadError).toBe(false);
  // Paid: the next return reads nothing more.
  await appGoes("background");
  await appGoes("active", true);
  expect(hold).toHaveBeenCalledTimes(3);
  await unmount();
});

// A read sent before the connection check failed landed after it, so the reconnect read thought
// the list was read since the loss, though a later read's failure owed one (review of #3197).
it("reads when the API answers a read the outage owes, after an older read landed", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0.5);
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["row"]); });
  await act(async () => { void result.current.load(); });
  reportDisconnected();
  await act(async () => { await jest.advanceTimersByTimeAsync(1_000); });
  await act(async () => { settles[1]!.resolve(["row"]); });
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[2]!.reject(serverUnreachableError()); });
  expect(hold).toHaveBeenCalledTimes(3);
  reportReconnected();
  await act(async () => { await jest.advanceTimersByTimeAsync(11_000); });
  expect(hold).toHaveBeenCalledTimes(4);
  await unmount();
  jest.restoreAllMocks();
});

// Control Centre or Face ID ("inactive", then "active", no return from the background) cleared
// what the outage owed, reading nothing (review of #3197): the next return reads it.
it("keeps what the outage owed through a glance at Control Centre", async () => {
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["row"]); });
  reportDisconnected();
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[1]!.reject(serverUnreachableError()); });
  await appGoes("inactive");
  await appGoes("active");
  expect(hold).toHaveBeenCalledTimes(2);
  await appGoes("background");
  reportReconnected();
  await appGoes("active", true);
  expect(hold).toHaveBeenCalledTimes(3);
  await unmount();
});

// The outage's read came, on screen: nothing is owed to a later return.
it("owes nothing once a read lands after the outage", async () => {
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["row"]); });
  reportDisconnected();
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[1]!.reject(serverUnreachableError()); });
  reportReconnected();
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[2]!.resolve(["row"]); });
  await appGoes("background");
  await appGoes("active", true);
  expect(hold).toHaveBeenCalledTimes(3);
  await unmount();
});

// A read that timed out with the API up: no outage was found, so no reconnect read will come,
// and the page reads it again itself (review of #3197).
it("reads again after a timeout with no outage found", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0.5);
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["row"]); });
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[1]!.reject(serverUnreachableError()); });
  await act(async () => { await jest.advanceTimersByTimeAsync(6_000); });
  expect(hold).toHaveBeenCalledTimes(3);
  await unmount();
  jest.restoreAllMocks();
});

it("pays a later outage failure even if an earlier read landed during the outage", async () => {
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  reportDisconnected();
  await act(async () => { await jest.advanceTimersByTimeAsync(10); settles[0]!.resolve(["old"]); });
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[1]!.reject(serverUnreachableError()); });
  reportReconnected();
  await act(async () => { await jest.advanceTimersByTimeAsync(10_001); });
  expect(hold).toHaveBeenCalledTimes(3);
  await act(async () => { settles[2]!.resolve(["new"]); });
  expect(result.current.loadError).toBe(false);
  await unmount();
});

// A page reading through a cache says when the rows last came from the server (`readAt`): a read
// owed by an outage is made when the API answers even when the cache was filled after the loss
// (Archived chats' drawer fetch), as the read that failed came after it (review of #3197).
it("pays an outage's owed read on the API's return when the cache says it is newer", async () => {
  const { hold, settles } = settledRead<string>();
  let cachedAt: number | undefined;
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold, () => cachedAt));
  await act(async () => { settles[0]!.resolve(["old"]); });
  reportDisconnected();
  await act(async () => { await jest.advanceTimersByTimeAsync(1_000); });
  cachedAt = Date.now();
  await act(async () => { void result.current.load(); });
  await act(async () => { settles[1]!.reject(serverUnreachableError()); });
  expect(result.current.loadError).toBe(true);
  await apiBack();
  expect(hold).toHaveBeenCalledTimes(3);
  await act(async () => { settles[2]!.resolve(["new"]); });
  expect(result.current.loadError).toBe(false);
  await unmount();
});

// Delete all with a read on its way: the read again the change made, over the emptied list, failed
// quietly and nothing read again, so the page stood empty however the server's list stood (review
// of #3197). It is read again once; failing again, its failure shows with the empty list's Retry.
it("reads again once by itself after an emptied list's read again fails, then shows the failure", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0.5);
  const { hold, settles } = settledRead<string>();
  const { result, unmount } = await renderHook(() => useFocusedList("token", hold));
  await act(async () => { settles[0]!.resolve(["a"]); });
  await act(async () => { void result.current.load(); });
  await act(async () => { result.current.setItems([]); });
  await act(async () => { settles[2]!.reject(new Error("500")); });
  expect(result.current.loadError).toBe(false);
  await act(async () => { await jest.advanceTimersByTimeAsync(6_000); });
  expect(hold).toHaveBeenCalledTimes(4);
  await act(async () => { settles[3]!.reject(new Error("500")); });
  expect(result.current.loadError).toBe(true);
  await act(async () => { await jest.advanceTimersByTimeAsync(10 * 60_000); });
  expect(hold).toHaveBeenCalledTimes(4);
  await unmount();
  jest.restoreAllMocks();
});
