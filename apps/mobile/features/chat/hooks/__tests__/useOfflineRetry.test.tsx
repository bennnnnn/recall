import { AccessibilityInfo, Platform } from "react-native";
import { act, renderHook } from "@testing-library/react-native";

import { useOfflineRetry, useSendWaiting, type OfflineQueued } from "@/features/chat/hooks/useOfflineRetry";
import type { ConnectivityStatus } from "@/lib/network/probe";

const mockNetwork = {
  isOffline: true,
  status: "no_internet" as ConnectivityStatus,
  recheck: jest.fn<Promise<ConnectivityStatus>, []>(),
};
jest.mock("@/contexts/NetworkContext", () => ({ useNetwork: () => mockNetwork }));
const mockWarn = jest.fn();
jest.mock("@/lib/haptics", () => ({ notifyWarning: () => mockWarn() }));
let mockFocused = true;
jest.mock("expo-router", () => ({ useIsFocused: () => mockFocused }));

beforeEach(() => {
  mockFocused = true;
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

// VoiceOver hears the card once, on the tap; TalkBack reads its live region.
it("announces the connection line on the tap, and the mic's tap buzzes", async () => {
  const announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility").mockImplementation(() => {});
  announce.mockClear(); // React Native's own mock keeps earlier tests' calls.
  try {
    const { hook } = await setup();
    mockNetwork.recheck.mockResolvedValue("no_internet");
    await act(async () => hook.result.current.notifyOfflineTap());
    expect(announce).toHaveBeenCalledTimes(1);
    expect(announce).toHaveBeenCalledWith("chat.offline_card");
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

// The owner, 2026-12-18, after ChatGPT: a message sent offline waits in the thread and goes out
// by itself once the connection is back and the chat can take it.
describe("a message sent offline", () => {
  function queued(
    send: (text: string, onBusy: () => void) => Promise<boolean>, text = "Hi",
  ): OfflineQueued & { restore: jest.Mock } {
    return { text, send: jest.fn(send), restore: jest.fn() };
  }

  async function withSender(ready = true) {
    const hook = await renderHook(
      ({ chatId, ready: r }: { chatId: string | null; ready: boolean }) => {
        const offline = useOfflineRetry(chatId);
        useSendWaiting({ ...offline, isOffline: mockNetwork.isOffline, ready: r });
        return offline;
      },
      { initialProps: { chatId: "chat-1" as string | null, ready } },
    );
    return hook;
  }

  function goOnline() {
    mockNetwork.isOffline = false;
    mockNetwork.status = "online";
  }

  it("waits in the thread with the card, and sends once the connection is back", async () => {
    mockNetwork.recheck.mockResolvedValue("no_internet");
    const hook = await withSender();
    const message = queued(async () => true);
    await act(async () => { hook.result.current.queueOfflineSend(message); });
    expect(hook.result.current.offlineFoot).toMatchObject({ text: "Hi", cardKey: "chat.offline_card" });
    expect(message.send).not.toHaveBeenCalled();

    goOnline();
    await act(async () => hook.rerender({ chatId: "chat-1", ready: true }));
    expect(message.send).toHaveBeenCalledTimes(1);
    expect(message.send).toHaveBeenCalledWith("Hi", expect.any(Function));
    expect(hook.result.current.offlineFoot).toBeNull();
    expect(message.restore).not.toHaveBeenCalled();
  });

  // Review of #3132: a second send replaced the first, which was lost.
  it("keeps one message waiting: a second send is turned away, its words left in the composer", async () => {
    mockNetwork.recheck.mockResolvedValue("no_internet");
    const hook = await withSender();
    let second: boolean | undefined;
    await act(async () => { hook.result.current.queueOfflineSend(queued(async () => true, "A")); });
    await act(async () => { second = hook.result.current.queueOfflineSend(queued(async () => true, "B")); });
    expect(second).toBe(false);
    expect(hook.result.current.offlineFoot?.text).toBe("A");
  });

  // Review of #3132: a chat still loading refused the send, and its words were dropped.
  it("waits for the chat to be ready before sending", async () => {
    mockNetwork.recheck.mockResolvedValue("no_internet");
    const hook = await withSender(false);
    const message = queued(async () => true);
    await act(async () => { hook.result.current.queueOfflineSend(message); });
    goOnline();
    await act(async () => hook.rerender({ chatId: "chat-1", ready: false }));
    expect(message.send).not.toHaveBeenCalled();
    await act(async () => hook.rerender({ chatId: "chat-1", ready: true }));
    expect(message.send).toHaveBeenCalledTimes(1);
  });

  it("returns the words when the send is refused for another reason", async () => {
    mockNetwork.recheck.mockResolvedValue("no_internet");
    const hook = await withSender();
    const message = queued(async () => false);
    await act(async () => { hook.result.current.queueOfflineSend(message); });
    goOnline();
    await act(async () => hook.rerender({ chatId: "chat-1", ready: true }));
    expect(message.restore).toHaveBeenCalledTimes(1);
  });

  // Review 1 of #3132: a tapped line went out first and the waiting message's words were dropped.
  it("keeps waiting through a send under way, and goes out once the chat takes it", async () => {
    mockNetwork.recheck.mockResolvedValue("no_internet");
    const hook = await withSender();
    let busyOnce = true;
    // As the real send does, a passing refusal is reported before anything is awaited.
    const message = queued(async (_text, onBusy) => {
      if (!busyOnce) return true;
      busyOnce = false;
      onBusy();
      return false;
    });
    await act(async () => { hook.result.current.queueOfflineSend(message); });
    goOnline();
    await act(async () => hook.rerender({ chatId: "chat-1", ready: true }));
    expect(message.send).toHaveBeenCalledTimes(1);
    expect(hook.result.current.offlineFoot?.text).toBe("Hi");
    await act(() => new Promise((resolve) => setTimeout(resolve, 600)));
    expect(message.send).toHaveBeenCalledTimes(2);
    expect(hook.result.current.offlineFoot).toBeNull();
    expect(message.restore).not.toHaveBeenCalled();
  });

  // Review 1 of #3132: a waiting message went out unseen under Settings, closing its keyboard.
  it("sends only while the chat is the screen on top", async () => {
    mockNetwork.recheck.mockResolvedValue("no_internet");
    const hook = await withSender();
    const message = queued(async () => true);
    await act(async () => { hook.result.current.queueOfflineSend(message); });
    goOnline();
    mockFocused = false;
    await act(async () => hook.rerender({ chatId: "chat-1", ready: true }));
    expect(message.send).not.toHaveBeenCalled();
    mockFocused = true;
    await act(async () => hook.rerender({ chatId: "chat-1", ready: true }));
    expect(message.send).toHaveBeenCalledTimes(1);
  });

  // Review 1 of #3132: "Can't reach Raylem" showed on a working connection while a reply streamed.
  it("shows no card while the connection is up and the message only waits for the chat", async () => {
    mockNetwork.recheck.mockResolvedValue("no_internet");
    const hook = await withSender(false);
    await act(async () => { hook.result.current.queueOfflineSend(queued(async () => true)); });
    goOnline();
    await act(async () => hook.rerender({ chatId: "chat-1", ready: false }));
    expect(hook.result.current.offlineFoot).toMatchObject({ text: "Hi", cardKey: null });
  });

  it("says the message will send when Raylem is back only when one waits", async () => {
    mockNetwork.recheck.mockResolvedValue("api_unreachable");
    mockNetwork.status = "api_unreachable";
    const hook = await withSender();
    await act(async () => hook.result.current.notifyOfflineTap());
    expect(hook.result.current.offlineFoot?.cardKey).toBe("chat.unreachable_card_plain");
    await act(async () => { hook.result.current.queueOfflineSend(queued(async () => true)); });
    expect(hook.result.current.offlineFoot?.cardKey).toBe("chat.unreachable_card");
  });

  // Review of #3132: a new chat's waiting message sent itself into a later new chat.
  it("returns the waiting words to their chat's draft when another chat opens, and never sends them", async () => {
    mockNetwork.recheck.mockResolvedValue("no_internet");
    const hook = await withSender();
    const message = queued(async () => true);
    await act(async () => { hook.result.current.queueOfflineSend(message); });
    await act(async () => hook.rerender({ chatId: "chat-2", ready: true }));
    expect(message.restore).toHaveBeenCalledTimes(1);
    expect(hook.result.current.offlineFoot).toBeNull();
    goOnline();
    await act(async () => hook.rerender({ chatId: "chat-1", ready: true }));
    expect(message.send).not.toHaveBeenCalled();
  });

  it("checks the connection again on Retry", async () => {
    mockNetwork.recheck.mockResolvedValue("no_internet");
    const hook = await withSender();
    await act(async () => { hook.result.current.queueOfflineSend(queued(async () => true)); });
    mockNetwork.recheck.mockClear();
    await act(async () => hook.result.current.offlineFoot?.onRetry());
    expect(mockNetwork.recheck).toHaveBeenCalledTimes(1);
  });
});

it("shows the card for a stopped tap only while offline, with no waiting message", async () => {
  mockNetwork.recheck.mockResolvedValue("no_internet");
  const { hook } = await setup();
  expect(hook.result.current.offlineFoot).toBeNull();
  await act(async () => hook.result.current.notifyOfflineTap());
  expect(hook.result.current.offlineFoot).toMatchObject({ cardKey: "chat.offline_card" });
  expect(hook.result.current.offlineFoot?.text).toBeUndefined();
  mockNetwork.isOffline = false;
  mockNetwork.status = "online";
  await act(async () => hook.rerender({ chatId: "chat-1" }));
  expect(hook.result.current.offlineFoot).toBeNull();
});

it("leaves the announcement to TalkBack's live region on Android", async () => {
  const announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility").mockImplementation(() => {});
  announce.mockClear();
  const os = Platform.OS;
  Platform.OS = "android";
  try {
    const { hook } = await setup();
    mockNetwork.recheck.mockResolvedValue("no_internet");
    await act(async () => hook.result.current.notifyOfflineTap());
    expect(announce).not.toHaveBeenCalled();
  } finally {
    Platform.OS = os;
    announce.mockRestore();
  }
});

// A load, upload or dictation that got no answer with the connection down says it on the card,
// only while the chat is the screen on top, and without a second connection check.
describe("a failure the connection caused", () => {
  const { registerConnectionCheck, sayUnlessConnectionDown } = jest.requireActual<
    typeof import("@/lib/network/connectionLine")
  >("@/lib/network/connectionLine");

  it.each([[true, true], [false, false]])("shows the card when the chat is on top (%s)", async (focused, shown) => {
    mockFocused = focused;
    const probe = jest.fn(async () => "no_internet" as ConnectivityStatus);
    const unregister = registerConnectionCheck(probe);
    try {
      const { hook } = await setup();
      const say = jest.fn();
      await act(async () => sayUnlessConnectionDown(say));
      expect(say).not.toHaveBeenCalled();
      expect(Boolean(hook.result.current.offlineFoot)).toBe(shown);
      expect(mockNetwork.recheck).not.toHaveBeenCalled();
    } finally {
      unregister();
    }
  });

  // Review 1 of #3132: VoiceOver read the status the screen still showed, not the one found.
  it("announces what the check found, not the status the screen still shows", async () => {
    const announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility").mockImplementation(() => {});
    announce.mockClear();
    mockNetwork.isOffline = false;
    mockNetwork.status = "online";
    const unregister = registerConnectionCheck(jest.fn(async () => "no_internet" as ConnectivityStatus));
    try {
      await setup();
      await act(async () => sayUnlessConnectionDown(jest.fn()));
      expect(announce).toHaveBeenCalledWith("chat.offline_card");
    } finally {
      unregister();
      announce.mockRestore();
    }
  });
});
