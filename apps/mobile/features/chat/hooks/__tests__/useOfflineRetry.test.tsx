import { act, renderHook } from "@testing-library/react-native";

import { useOfflineRetry } from "@/features/chat/hooks/useOfflineRetry";
import type { ConnectivityStatus } from "@/lib/networkProbe";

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
  const send = jest.fn();
  const hook = await renderHook(() => useOfflineRetry(showNotice, t));
  hook.result.current.sendRef.current = send;
  return { showNotice, send, hook };
}

it("says why the send stopped, with Retry, by what is down", async () => {
  const { showNotice, hook } = await setup();
  await act(async () => hook.result.current.notifyOfflineBlocked());
  expect(showNotice).toHaveBeenCalledWith("common.no_internet", "cloud-off", "warning", expect.objectContaining({ label: "common.retry" }));
  mockNetwork.status = "api_unreachable";
  await hook.rerender({});
  await act(async () => hook.result.current.notifyOfflineBlocked());
  expect(showNotice.mock.calls.at(-1)?.[0]).toBe("common.api_unreachable");
});

it("Retry sends the words once the screen sees the connection back", async () => {
  const { showNotice, send, hook } = await setup();
  mockNetwork.recheck.mockResolvedValue("online");
  await act(async () => hook.result.current.notifyOfflineBlocked());
  await act(async () => showNotice.mock.calls[0][3].onPress());
  // Still offline in this render: nothing is sent on a stale connection.
  expect(send).not.toHaveBeenCalled();
  mockNetwork.isOffline = false;
  mockNetwork.status = "online";
  await hook.rerender({});
  expect(send).toHaveBeenCalledTimes(1);
  await hook.rerender({});
  expect(send).toHaveBeenCalledTimes(1);
});

it("Retry that finds the connection still down says so again and sends nothing", async () => {
  const { showNotice, send, hook } = await setup();
  mockNetwork.recheck.mockResolvedValue("no_internet");
  await act(async () => hook.result.current.notifyOfflineBlocked());
  await act(async () => showNotice.mock.calls[0][3].onPress());
  expect(showNotice).toHaveBeenCalledTimes(2);
  expect(send).not.toHaveBeenCalled();
});
