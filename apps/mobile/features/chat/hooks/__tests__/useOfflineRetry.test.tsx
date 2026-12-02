import { act, renderHook } from "@testing-library/react-native";

import { useOfflineRetry } from "@/features/chat/hooks/useOfflineRetry";
import type { ConnectivityStatus } from "@/lib/network/probe";

const mockNetwork = {
  isOffline: true,
  status: "no_internet" as ConnectivityStatus,
  recheck: jest.fn<Promise<ConnectivityStatus>, []>(),
};
jest.mock("@/contexts/NetworkContext", () => ({ useNetwork: () => mockNetwork }));

const t = ((key: string) => key) as never;

beforeEach(() => {
  mockNetwork.isOffline = true;
  mockNetwork.status = "no_internet";
  mockNetwork.recheck.mockReset();
});

async function setup() {
  const showNotice = jest.fn();
  const dismissNotice = jest.fn();
  const retry = jest.fn();
  const hook = await renderHook(
    ({ chatId }: { chatId: string | null }) => useOfflineRetry(showNotice, dismissNotice, t, chatId),
    { initialProps: { chatId: "chat-1" } },
  );
  return { showNotice, dismissNotice, retry, hook };
}

const pressRetry = (showNotice: jest.Mock) => showNotice.mock.calls.at(-1)[3].onPress();

it("says why the action stopped, with Retry, by what is down", async () => {
  const { showNotice, hook } = await setup();
  await act(async () => hook.result.current.notifyOfflineBlocked());
  expect(showNotice).toHaveBeenCalledWith("common.no_internet", "cloud-off", "warning", expect.objectContaining({ label: "common.retry" }));
  mockNetwork.status = "api_unreachable";
  await hook.rerender({ chatId: "chat-1" });
  await act(async () => hook.result.current.notifyOfflineBlocked());
  expect(showNotice.mock.calls.at(-1)?.[0]).toBe("common.api_unreachable");
});

it("Retry runs the stopped action once the screen sees the connection back", async () => {
  const { showNotice, retry, hook } = await setup();
  mockNetwork.recheck.mockResolvedValue("online");
  await act(async () => hook.result.current.notifyOfflineBlocked(retry));
  await act(async () => pressRetry(showNotice));
  // Still offline in this render: nothing runs on a stale connection.
  expect(retry).not.toHaveBeenCalled();
  mockNetwork.isOffline = false;
  mockNetwork.status = "online";
  await hook.rerender({ chatId: "chat-1" });
  expect(retry).toHaveBeenCalledTimes(1);
  await hook.rerender({ chatId: "chat-1" });
  expect(retry).toHaveBeenCalledTimes(1);
});

// The notice says what the recheck found, not what the render that showed it knew.
it("Retry that finds the connection still down says what it found and runs nothing", async () => {
  const { showNotice, retry, hook } = await setup();
  mockNetwork.recheck.mockResolvedValue("api_unreachable");
  await act(async () => hook.result.current.notifyOfflineBlocked(retry));
  await act(async () => pressRetry(showNotice));
  expect(showNotice).toHaveBeenCalledTimes(2);
  expect(showNotice.mock.calls[1][0]).toBe("common.api_unreachable");
  expect(retry).not.toHaveBeenCalled();
});

it("opening another chat drops the notice and its retry", async () => {
  const { showNotice, dismissNotice, retry, hook } = await setup();
  mockNetwork.recheck.mockResolvedValue("online");
  await act(async () => hook.result.current.notifyOfflineBlocked(retry));
  await hook.rerender({ chatId: "chat-2" });
  expect(dismissNotice).toHaveBeenCalledTimes(1);
  await act(async () => pressRetry(showNotice));
  mockNetwork.isOffline = false;
  mockNetwork.status = "online";
  await hook.rerender({ chatId: "chat-2" });
  expect(retry).not.toHaveBeenCalled();
});

// A newer probe found it down again: the retry does not wait for minutes and run unseen.
it("drops a retry the screen did not see the connection back for in time", async () => {
  const now = jest.spyOn(Date, "now").mockReturnValue(1_000_000);
  try {
    const { showNotice, retry, hook } = await setup();
    mockNetwork.recheck.mockResolvedValue("online");
    await act(async () => hook.result.current.notifyOfflineBlocked(retry));
    await act(async () => pressRetry(showNotice));
    now.mockReturnValue(1_000_000 + 60_000);
    mockNetwork.isOffline = false;
    mockNetwork.status = "online";
    await hook.rerender({ chatId: "chat-1" });
    expect(retry).not.toHaveBeenCalled();
  } finally {
    now.mockRestore();
  }
});
