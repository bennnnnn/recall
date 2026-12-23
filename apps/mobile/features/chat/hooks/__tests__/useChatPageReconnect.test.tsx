import { act, render } from "@testing-library/react-native";

import { drawerClosed, registerDrawer } from "@/features/chat/drawer/drawer";
import { useChatPageReconnect } from "@/features/chat/hooks/useChatPageReconnect";
import { noteChatPageRead } from "@/features/chat/model/pageReads";
import { readStamp } from "@/lib/network/outage";
import { reportDisconnected, reportReconnected } from "@/lib/network/reconnectRefresh";

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 1 }));
jest.mock("expo-router", () => {
  const { useEffect } = jest.requireActual<typeof import("react")>("react");
  return {
    // `mockFocused`: false is a screen pushed over the chat; a rerender applies it.
    useFocusEffect: (effect: () => void | (() => void)) => {
      const focused = mockFocused;
      useEffect(() => (focused ? effect() : undefined), [effect, focused]);
    },
  };
});

// The app's AppState listeners, so a test can send the app to the background and back.
const mockAppListeners = new Set<(state: string) => void>();
jest.mock("@/lib/foregroundRefresh", () => {
  const actual = jest.requireActual<typeof import("@/lib/foregroundRefresh")>("@/lib/foregroundRefresh");
  return {
    ...actual,
    onAppStateChange: (listener: (state: string) => void) => {
      mockAppListeners.add(listener);
      return () => { mockAppListeners.delete(listener); };
    },
  };
});
function appState(state: "background" | "active"): void {
  for (const listener of mockAppListeners) listener(state);
}

let mockFocused = true;
let busy = false;
let drawerOpen = false;
const refetch = jest.fn<Promise<number | undefined>, [string, () => boolean, { force: true; signal: AbortSignal }]>(async () => undefined);

function Probe({ chatId }: { chatId: string | null }) {
  useChatPageReconnect({ chatId, busy: () => busy, refetch });
  return null;
}

/** The API back, then the longest wait. */
async function apiBack(): Promise<void> {
  await act(async () => {
    reportReconnected();
    jest.advanceTimersByTime(10_000);
  });
}

let unregisterDrawer: () => void = () => {};
beforeEach(() => {
  jest.useFakeTimers();
  mockFocused = true;
  busy = false;
  drawerOpen = false;
  refetch.mockClear();
  unregisterDrawer = registerDrawer(jest.fn(), jest.fn(), () => drawerOpen);
});
afterEach(() => {
  unregisterDrawer();
  jest.useRealTimers();
  jest.restoreAllMocks();
});

it("reads the open chat's page once the API is back", async () => {
  await render(<Probe chatId="c1" />);
  await apiBack();
  expect(refetch).toHaveBeenCalledTimes(1);
  expect(refetch).toHaveBeenCalledWith("c1", expect.any(Function), { force: true, signal: expect.any(AbortSignal) });
});

// Review of #3190: a reconnect read still out for a chat the user left kept its requests running.
it("stops a reconnect read still out when another chat opens, not when a screen covers it", async () => {
  refetch.mockImplementation(() => new Promise(() => {}));
  const view = await render(<Probe chatId="c1" />);
  await apiBack();
  const { signal } = refetch.mock.calls[0][2];
  mockFocused = false;
  await view.rerender(<Probe chatId="c1" />);
  expect(signal.aborted).toBe(false);
  mockFocused = true;
  await view.rerender(<Probe chatId="c2" />);
  expect(signal.aborted).toBe(true);
  refetch.mockReset().mockImplementation(async () => undefined);
});

it("leaves a new chat, a page under the drawer, and a page a load or a turn is bringing", async () => {
  const view = await render(<Probe chatId={null} />);
  await apiBack();
  await view.rerender(<Probe chatId="c1" />);
  drawerOpen = true;
  await apiBack();
  drawerOpen = false;
  busy = true;
  await apiBack();
  expect(refetch).not.toHaveBeenCalled();
});

it("leaves the page when the drawer opens over it during the wait", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0.5);
  await render(<Probe chatId="c1" />);
  await act(async () => {
    reportReconnected();
    jest.advanceTimersByTime(4000);
  });
  drawerOpen = true;
  await act(async () => { jest.advanceTimersByTime(6000); });
  expect(refetch).not.toHaveBeenCalled();
});

it("leaves a page a read brought since the connection was lost, not one read before it", async () => {
  await render(<Probe chatId="c1" />);
  noteChatPageRead("c1", readStamp());
  jest.advanceTimersByTime(1000);
  reportDisconnected();
  await apiBack();
  expect(refetch).toHaveBeenCalledTimes(1);

  // A reply's page, read as the API came back, before the check saw it.
  reportDisconnected();
  jest.advanceTimersByTime(1000);
  noteChatPageRead("c1", readStamp());
  await apiBack();
  expect(refetch).toHaveBeenCalledTimes(1);
});

it("forces a fresh page after the drawer closes even inside the stale window", async () => {
  await render(<Probe chatId="recent" />);
  noteChatPageRead("recent", readStamp());
  jest.advanceTimersByTime(1000);
  reportDisconnected();
  drawerOpen = true;
  await apiBack();
  expect(refetch).not.toHaveBeenCalled();
  drawerOpen = false;
  await act(async () => {
    drawerClosed.emit();
    await jest.advanceTimersByTimeAsync(0); // The read waits a tick for a screen the drawer opened.
  });
  expect(refetch).toHaveBeenCalledWith("recent", expect.any(Function), { force: true, signal: expect.any(AbortSignal) });
});

/** Lets each settled read run its follow-up before the clock moves. */
async function wait(ms: number): Promise<void> {
  await act(async () => { await jest.advanceTimersByTimeAsync(ms); });
}

it("reads a page again after a failed read, at 5 s then 10 s, and then stops", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0);
  refetch.mockRejectedValue(new Error("offline"));
  await render(<Probe chatId="c1" />);
  await act(async () => { reportReconnected(); });
  await wait(0);
  expect(refetch).toHaveBeenCalledTimes(1);
  await wait(4999);
  expect(refetch).toHaveBeenCalledTimes(1);
  await wait(1);
  expect(refetch).toHaveBeenCalledTimes(2);
  await wait(9999);
  expect(refetch).toHaveBeenCalledTimes(2);
  await wait(1);
  expect(refetch).toHaveBeenCalledTimes(3);
  await wait(120_000);
  expect(refetch).toHaveBeenCalledTimes(3);
  refetch.mockReset();
  refetch.mockImplementation(async () => undefined);
});

it("stops once a read brings the page", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0);
  refetch.mockImplementationOnce(async () => {
    noteChatPageRead("c1", readStamp());
    return undefined;
  });
  await render(<Probe chatId="c1" />);
  reportDisconnected();
  await act(async () => { reportReconnected(); });
  await wait(60_000);
  expect(refetch).toHaveBeenCalledTimes(1);
});

it("waits out the server's Retry-After before reading again", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0);
  refetch.mockResolvedValueOnce(60_000);
  await render(<Probe chatId="c1" />);
  reportDisconnected();
  await act(async () => { reportReconnected(); });
  await wait(59_999);
  expect(refetch).toHaveBeenCalledTimes(1);
  await wait(1);
  expect(refetch).toHaveBeenCalledTimes(2);
});

// Review of #3190: a retry due while the app was away waits for its return, and a return before
// the server's Retry-After still waits it out.
it("holds a scheduled read while the app is in the background, within the server's Retry-After", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0);
  refetch.mockResolvedValueOnce(60_000);
  await render(<Probe chatId="c1" />);
  reportDisconnected();
  await act(async () => { reportReconnected(); });
  await wait(0);
  expect(refetch).toHaveBeenCalledTimes(1);
  await act(async () => { appState("background"); });
  await act(async () => { appState("active"); });
  await wait(30_000);
  expect(refetch).toHaveBeenCalledTimes(1); // Back early: the Retry-After still stands.
  await act(async () => { appState("background"); });
  await wait(60_000);
  expect(refetch).toHaveBeenCalledTimes(1); // Due while away: no read off screen.
  await act(async () => { appState("active"); });
  expect(refetch).toHaveBeenCalledTimes(2);
  await wait(10_000); // Its last retry keeps its own wait.
  expect(refetch).toHaveBeenCalledTimes(3);
});

// Review of #3190: a screen pushed over the chat dropped the retry with its timer, and the return
// read at once, inside the server's Retry-After.
// The deadline is the refetch's own (`useSilentRefetchChat`): asked inside it, it sends nothing
// and answers the time left, which the hook waits out.
it("keeps the server's Retry-After across a screen pushed over the chat", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0);
  let until = 0;
  const sent: number[] = [];
  refetch.mockImplementation(async () => {
    if (Date.now() < until) return until - Date.now();
    sent.push(Date.now());
    if (sent.length > 1) return undefined;
    until = Date.now() + 60_000;
    return 60_000;
  });
  const view = await render(<Probe chatId="c1" />);
  reportDisconnected();
  await act(async () => { reportReconnected(); });
  await wait(0);
  expect(sent).toHaveLength(1);
  mockFocused = false;
  await view.rerender(<Probe chatId="c1" />);
  await wait(5_000);
  mockFocused = true;
  await view.rerender(<Probe chatId="c1" />);
  await wait(54_999);
  expect(sent).toHaveLength(1);
  await wait(1);
  expect(sent).toHaveLength(2);
  refetch.mockImplementation(async () => undefined);
});

// Review of #3190: a read that outlived the outage it was for kept its work "running", and the
// return from a screen that covered the chat when the API came back again read nothing.
it("lets a later return read the chat when its read outlived the outage it was for", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0);
  let land: (value: undefined) => void = () => {};
  refetch.mockImplementationOnce(() => new Promise((resolve) => { land = resolve; }));
  const view = await render(<Probe chatId="c1" />);
  reportDisconnected();
  await act(async () => { reportReconnected(); });
  await wait(0);
  expect(refetch).toHaveBeenCalledTimes(1);
  await act(async () => { reportDisconnected(); });
  await act(async () => { land(undefined); });
  mockFocused = false;
  await view.rerender(<Probe chatId="c1" />);
  await act(async () => { reportReconnected(); });
  mockFocused = true;
  await view.rerender(<Probe chatId="c1" />);
  await wait(0);
  expect(refetch).toHaveBeenCalledTimes(2);
});

// Review of #3190: the app left during the reconnect's wait, which the background cancels, and
// came back within the stale window: the return's own read skipped the chat.
it("reads on the app's return a chat whose reconnect wait the background cut short", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0.5);
  await render(<Probe chatId="c1" />);
  reportDisconnected();
  await act(async () => { reportReconnected(); });
  await act(async () => { appState("background"); });
  await wait(20_000);
  expect(refetch).not.toHaveBeenCalled();
  await act(async () => { appState("active"); });
  expect(refetch).toHaveBeenCalledTimes(1);
});

it("drops a scheduled read when the chat changes", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0);
  const view = await render(<Probe chatId="c1" />);
  reportDisconnected();
  await act(async () => { reportReconnected(); });
  await wait(0);
  expect(refetch).toHaveBeenCalledTimes(1);
  await view.rerender(<Probe chatId="c2" />);
  await wait(60_000);
  expect(refetch).toHaveBeenCalledTimes(1);
});

it("lets a read already out land when a screen covers the chat", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0);
  let land: (value: undefined) => void = () => {};
  refetch.mockReturnValueOnce(new Promise((resolve) => { land = resolve; }));
  const view = await render(<Probe chatId="c1" />);
  reportDisconnected();
  await act(async () => { reportReconnected(); });
  await wait(0);
  expect(refetch).toHaveBeenCalledTimes(1);
  const cancelled = refetch.mock.calls[0][1];
  await view.unmount();
  expect(cancelled()).toBe(false);
  await act(async () => { land(undefined); });
  await wait(60_000);
  expect(refetch).toHaveBeenCalledTimes(1);
});

// Review of #3190: the API came back while Settings or To-do covered the chat (or a pushed screen
// dropped the read a turn held): the chat showed its thread from before the outage.
it("reads on its return a chat a screen covered when the API came back", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0);
  const view = await render(<Probe chatId="c1" />);
  reportDisconnected();
  mockFocused = false;
  await view.rerender(<Probe chatId="c1" />);
  await act(async () => { reportReconnected(); });
  await wait(10_000);
  expect(refetch).not.toHaveBeenCalled();
  mockFocused = true;
  await view.rerender(<Probe chatId="c1" />);
  await wait(0);
  expect(refetch).toHaveBeenCalledTimes(1);
  // Read since the loss: another return reads nothing more.
  mockFocused = false;
  await view.rerender(<Probe chatId="c1" />);
  noteChatPageRead("c1", readStamp());
  mockFocused = true;
  await view.rerender(<Probe chatId="c1" />);
  await wait(60_000);
  expect(refetch).toHaveBeenCalledTimes(1);
});

it("asks no read of a chat first opened after the API came back: its open reads it", async () => {
  reportDisconnected();
  await act(async () => { reportReconnected(); });
  await render(<Probe chatId="c9" />);
  await wait(60_000);
  expect(refetch).not.toHaveBeenCalled();
});

// The drawer closes a moment before a screen it opened covers the chat: no read for a chat
// about to be covered.
it("reads nothing when the drawer closes onto a screen that covers the chat", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0);
  const view = await render(<Probe chatId="c1" />);
  reportDisconnected();
  drawerOpen = true;
  await act(async () => { reportReconnected(); });
  await wait(0);
  expect(refetch).not.toHaveBeenCalled();
  drawerOpen = false;
  await act(async () => { drawerClosed.emit(); });
  mockFocused = false;
  await view.rerender(<Probe chatId="c1" />);
  await wait(60_000);
  expect(refetch).not.toHaveBeenCalled();
});
