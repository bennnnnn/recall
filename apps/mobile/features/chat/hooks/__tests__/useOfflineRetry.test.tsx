import { AccessibilityInfo } from "react-native";
import { act, renderHook } from "@testing-library/react-native";

import { useOfflineRetry } from "@/features/chat/hooks/useOfflineRetry";
import type { ConnectivityStatus } from "@/lib/network/probe";

const mockNetwork = {
  isOffline: true,
  status: "no_internet" as ConnectivityStatus,
  recheck: jest.fn<Promise<ConnectivityStatus>, []>(),
};
jest.mock("@/contexts/NetworkContext", () => ({ useNetwork: () => mockNetwork }));
const mockWarn = jest.fn();
jest.mock("@/lib/haptics", () => ({ notifyWarning: () => mockWarn() }));

beforeEach(() => {
  mockNetwork.isOffline = true;
  mockNetwork.status = "no_internet";
  mockNetwork.recheck.mockReset();
  mockWarn.mockReset();
});

async function setup() {
  const retry = jest.fn();
  const hook = await renderHook(
    ({ chatId }: { chatId: string | null }) => useOfflineRetry(chatId),
    { initialProps: { chatId: "chat-1" } },
  );
  return { retry, hook };
}

it("checks the connection at once and runs nothing while it is down", async () => {
  const { retry, hook } = await setup();
  mockNetwork.recheck.mockResolvedValue("no_internet");
  await act(async () => hook.result.current.notifyOfflineBlocked(retry));
  expect(mockNetwork.recheck).toHaveBeenCalledTimes(1);
  expect(retry).not.toHaveBeenCalled();
});

it("runs the stopped action once the screen sees the connection back", async () => {
  const { retry, hook } = await setup();
  mockNetwork.recheck.mockResolvedValue("online");
  await act(async () => hook.result.current.notifyOfflineBlocked(retry));
  // Still offline in this render: nothing runs on a stale connection.
  expect(retry).not.toHaveBeenCalled();
  mockNetwork.isOffline = false;
  mockNetwork.status = "online";
  await hook.rerender({ chatId: "chat-1" });
  expect(retry).toHaveBeenCalledTimes(1);
  await hook.rerender({ chatId: "chat-1" });
  expect(retry).toHaveBeenCalledTimes(1);
});

// VoiceOver and TalkBack do not hear a line that did not change: the tap says it.
it("announces the connection line on the tap, and the mic's tap buzzes", async () => {
  const announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility").mockImplementation(() => {});
  try {
    const { hook } = await setup();
    mockNetwork.recheck.mockResolvedValue("no_internet");
    await act(async () => hook.result.current.notifyOfflineTap());
    expect(announce).toHaveBeenCalledWith("common.no_internet");
    expect(mockWarn).toHaveBeenCalledTimes(1);
    expect(mockNetwork.recheck).toHaveBeenCalledTimes(1);
  } finally {
    announce.mockRestore();
  }
});

// An earlier check found it back while the screen still showed it down; a newer tap's check then
// found it down again: neither tap's action runs when the screen sees the connection back.
it("drops the retry when a newer tap's check finds the connection down", async () => {
  const { retry, hook } = await setup();
  const newer = jest.fn();
  mockNetwork.recheck.mockResolvedValueOnce("online");
  await act(async () => hook.result.current.notifyOfflineBlocked(retry));
  mockNetwork.recheck.mockResolvedValueOnce("no_internet");
  await act(async () => hook.result.current.notifyOfflineBlocked(newer));
  mockNetwork.isOffline = false;
  mockNetwork.status = "online";
  await hook.rerender({ chatId: "chat-1" });
  expect(retry).not.toHaveBeenCalled();
  expect(newer).not.toHaveBeenCalled();
});

it("a check that finds the connection still down runs nothing later", async () => {
  const { retry, hook } = await setup();
  mockNetwork.recheck.mockResolvedValue("api_unreachable");
  await act(async () => hook.result.current.notifyOfflineBlocked(retry));
  mockNetwork.isOffline = false;
  mockNetwork.status = "online";
  await hook.rerender({ chatId: "chat-1" });
  expect(retry).not.toHaveBeenCalled();
});

it("opening another chat drops the retry", async () => {
  const { retry, hook } = await setup();
  let answer: (status: ConnectivityStatus) => void = () => {};
  mockNetwork.recheck.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
  await act(async () => { hook.result.current.notifyOfflineBlocked(retry); });
  await hook.rerender({ chatId: "chat-2" });
  await act(async () => answer("online"));
  mockNetwork.isOffline = false;
  mockNetwork.status = "online";
  await hook.rerender({ chatId: "chat-2" });
  expect(retry).not.toHaveBeenCalled();
});

// A newer probe found it down again: the retry does not wait for minutes and run unseen.
it("drops a retry the screen did not see the connection back for in time", async () => {
  const now = jest.spyOn(Date, "now").mockReturnValue(1_000_000);
  try {
    const { retry, hook } = await setup();
    mockNetwork.recheck.mockResolvedValue("online");
    await act(async () => hook.result.current.notifyOfflineBlocked(retry));
    now.mockReturnValue(1_000_000 + 60_000);
    mockNetwork.isOffline = false;
    mockNetwork.status = "online";
    await hook.rerender({ chatId: "chat-1" });
    expect(retry).not.toHaveBeenCalled();
  } finally {
    now.mockRestore();
  }
});

// Ten taps with the API down started ten probes: taps share the one on its way.
it("shares one check between taps while it is on its way", async () => {
  const { hook } = await setup();
  let answer: (status: ConnectivityStatus) => void = () => {};
  mockNetwork.recheck.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
  await act(async () => {
    hook.result.current.notifyOfflineBlocked();
    hook.result.current.notifyOfflineBlocked();
    hook.result.current.notifyOfflineTap();
  });
  expect(mockNetwork.recheck).toHaveBeenCalledTimes(1);
  await act(async () => answer("no_internet"));
});

// The loop found the connection back first and the line was tapped again (it went out): the
// slow check's "online" runs nothing a second time.
it("drops a retry whose check answers after the screen saw the connection back", async () => {
  const { retry, hook } = await setup();
  let answer: (status: ConnectivityStatus) => void = () => {};
  mockNetwork.recheck.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
  await act(async () => { hook.result.current.notifyOfflineBlocked(retry); });
  mockNetwork.isOffline = false;
  mockNetwork.status = "online";
  await hook.rerender({ chatId: "chat-1" });
  await act(async () => answer("online"));
  await hook.rerender({ chatId: "chat-1" });
  expect(retry).not.toHaveBeenCalled();
});
