import { act, render } from "@testing-library/react-native";

import { drawerClosed, registerDrawer } from "@/features/chat/drawer/drawer";
import { useChatPageReconnect } from "@/features/chat/hooks/useChatPageReconnect";
import { noteChatPageRead } from "@/features/chat/model/pageReads";
import { reportDisconnected, reportReconnected } from "@/lib/network/reconnectRefresh";

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 1 }));
jest.mock("expo-router", () => {
  const { useEffect } = jest.requireActual<typeof import("react")>("react");
  return {
    useFocusEffect: (effect: () => void | (() => void)) => {
      useEffect(effect, [effect]);
    },
  };
});

let busy = false;
let drawerOpen = false;
const refetch = jest.fn<Promise<number | undefined>, [string, () => boolean, { force: true }]>(async () => undefined);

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
  expect(refetch).toHaveBeenCalledWith("c1", expect.any(Function), { force: true });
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
  noteChatPageRead("c1");
  jest.advanceTimersByTime(1000);
  reportDisconnected();
  await apiBack();
  expect(refetch).toHaveBeenCalledTimes(1);

  // A reply's page, read as the API came back, before the check saw it.
  reportDisconnected();
  jest.advanceTimersByTime(1000);
  noteChatPageRead("c1");
  await apiBack();
  expect(refetch).toHaveBeenCalledTimes(1);
});

it("forces a fresh page after the drawer closes even inside the stale window", async () => {
  await render(<Probe chatId="recent" />);
  noteChatPageRead("recent");
  jest.advanceTimersByTime(1000);
  reportDisconnected();
  drawerOpen = true;
  await apiBack();
  expect(refetch).not.toHaveBeenCalled();
  drawerOpen = false;
  await act(async () => { drawerClosed.emit(); });
  expect(refetch).toHaveBeenCalledWith("recent", expect.any(Function), { force: true });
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
    noteChatPageRead("c1");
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
