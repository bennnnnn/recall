import type React from "react";
import { AppState } from "react-native";
import { act, renderHook } from "@testing-library/react-native";

import { NavigationActionsProvider, useNavigationActions } from "@/contexts/NavigationActions";
import { useWelcomePlans } from "@/features/billing/hooks/useWelcomePlans";
import { useQuotaNudge } from "@/features/chat/hooks/useQuotaNudge";
import { fetchTodayUsage } from "@/lib/cache/usageCache";
import { takePlansOffer } from "@/features/billing/model/welcomePlans";
import type { User } from "@/lib/api/types";
import type { Usage } from "@/lib/api";

const mockGetToken = () => "token";
jest.mock("@/contexts/accountSession", () => ({ useAccountSession: () => ({ account: "free-user:0", getToken: mockGetToken }) }));
jest.mock("@/lib/cache/usageCache", () => ({ fetchTodayUsage: jest.fn() }));

// The launch cache paints every plan "free" (lib/auth/cachedUser.ts): a Plus or Pro account got
// the day's plans sheet before /auth/me answered, and a free one "store unavailable" before
// RevenueCat was set up.

let mockProfileValidated = false;
jest.mock("@/contexts/AuthContext", () => ({
  useAuthOptional: () => ({ profileValidated: mockProfileValidated }),
}));

const mockStore = { ready: false, listeners: new Set<() => void>() };
jest.mock("@/features/billing/model/purchases", () => ({
  isStoreReady: () => mockStore.ready,
  subscribeStoreReady: (listener: () => void) => {
    mockStore.listeners.add(listener);
    return () => mockStore.listeners.delete(listener);
  },
}));

jest.mock("@/features/billing/model/welcomePlans", () => ({
  takePlansOffer: jest.fn(async (_moment, _now, present) => present("nudge") ? "nudge" : null),
}));

const cachedPro = { id: "u1", plan: "free" } as User;
const freeUser = { id: "u1", plan: "free" } as User;
const proUser = { id: "u1", plan: "pro" } as User;

function setStoreReady(ready: boolean) {
  mockStore.ready = ready;
  mockStore.listeners.forEach((listener) => listener());
}

async function mountHook(user: User, outOfCredit = false) {
  const open = jest.fn();
  const hook = await renderHook(
    (props: { user: User; outOfCredit: boolean }) =>
      useWelcomePlans({ user: props.user, busy: false, outOfCredit: props.outOfCredit, usageReady: true, open }),
    { initialProps: { user, outOfCredit } },
  );
  await act(async () => {});
  return { open, hook };
}

beforeEach(() => {
  jest.clearAllMocks();
  AppState.currentState = "active";
  mockProfileValidated = false;
  mockStore.ready = false;
  mockStore.listeners.clear();
});

it("offers nothing on the launch cache's plan, before the server has said it", async () => {
  mockStore.ready = true;
  const { open } = await mountHook(cachedPro, true);
  expect(takePlansOffer).not.toHaveBeenCalled();
  expect(open).not.toHaveBeenCalled();
});

it("never offers a paid account the plans once the server says its plan", async () => {
  mockStore.ready = true;
  mockProfileValidated = true;
  const { open } = await mountHook(proUser, true);
  expect(takePlansOffer).not.toHaveBeenCalled();
  expect(open).not.toHaveBeenCalled();
});

it("offers a free account the plans only once the store can sell them", async () => {
  mockProfileValidated = true;
  const { open } = await mountHook(freeUser);
  expect(takePlansOffer).not.toHaveBeenCalled();

  await act(async () => {
    setStoreReady(true);
  });
  expect(takePlansOffer).toHaveBeenCalledWith("open", expect.any(Number), expect.any(Function));
  expect(open).toHaveBeenCalledWith("nudge");
});

it("keeps automatic offers away when the daily limit is reached", async () => {
  mockProfileValidated = true;
  mockStore.ready = true;
  const { open } = await mountHook(freeUser, true);
  expect(takePlansOffer).not.toHaveBeenCalled();
  expect(open).not.toHaveBeenCalled();
});

it("discards an automatic offer that resolves after the limit is reached", async () => {
  mockProfileValidated = true;
  mockStore.ready = true;
  let present!: (offer: "nudge") => boolean;
  jest.mocked(takePlansOffer).mockImplementationOnce(async (_moment, _now, show) => {
    present = show!;
    return null;
  });
  const { open, hook } = await mountHook(freeUser);
  await hook.rerender({ user: freeUser, outOfCredit: true });
  expect(present("nudge")).toBe(false);
  expect(open).not.toHaveBeenCalled();
});

it("discards a pending automatic offer when a reply starts", async () => {
  mockProfileValidated = true;
  mockStore.ready = true;
  let present!: (offer: "nudge") => boolean;
  jest.mocked(takePlansOffer).mockImplementationOnce(async (_moment, _now, show) => {
    present = show!;
    return null;
  });
  const open = jest.fn();
  const hook = await renderHook(({ busy }: { busy: boolean }) => useWelcomePlans({
    user: freeUser, busy, outOfCredit: false, usageReady: true, open,
  }), { initialProps: { busy: false } });
  await hook.rerender({ busy: true });
  expect(present("nudge")).toBe(false);
  expect(open).not.toHaveBeenCalled();
});

it.each([0, 10])("waits for usage before an immediate local offer (messages used %s)", async (messagesUsed) => {
  mockProfileValidated = true;
  mockStore.ready = true;
  let resolve!: (usage: Usage) => void;
  jest.mocked(fetchTodayUsage).mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  const open = jest.fn();
  const hook = await renderHook(() => {
    const quota = useQuotaNudge({ isPaid: false });
    useWelcomePlans({ user: freeUser, busy: false, outOfCredit: quota.outOfMessages, usageReady: quota.usageReady, open });
    return quota;
  });
  expect(hook.result.current.usageReady).toBe(false);
  expect(takePlansOffer).not.toHaveBeenCalled();
  await act(async () => { resolve({ date: "2026-12-16", remaining: 99_000, used_tokens: 1_000, daily_limit: 100_000, messages_used: messagesUsed, daily_messages: 10 }); });
  expect(hook.result.current.usageReady).toBe(true);
  expect(hook.result.current.outOfMessages).toBe(messagesUsed === 10);
  if (messagesUsed === 10) expect(open).not.toHaveBeenCalled();
  else expect(open).toHaveBeenCalledWith("nudge");
});

it("does not offer over a hidden chat or reopen an offer when typing ends", async () => {
  mockStore.ready = true;
  mockProfileValidated = true;
  const open = jest.fn();
  const hook = await renderHook(({ blocked }: { blocked: boolean }) => useWelcomePlans({
    user: freeUser, busy: false, blocked, usageReady: true, outOfCredit: false, open,
  }), { initialProps: { blocked: true } });
  await hook.rerender({ blocked: false });
  expect(takePlansOffer).not.toHaveBeenCalled();
  expect(open).not.toHaveBeenCalled();
});

it("only checks again after background, never after a temporary inactive state", async () => {
  mockStore.ready = true;
  mockProfileValidated = true;
  let change!: (state: "active" | "inactive" | "background") => void;
  const spy = jest.spyOn(AppState, "addEventListener").mockImplementation((_type, listener) => {
    change = listener;
    return { remove: jest.fn() };
  });
  try {
    await mountHook(freeUser);
    await act(async () => { change("inactive"); change("active"); });
    expect(takePlansOffer).toHaveBeenCalledTimes(1);
    await act(async () => { change("background"); change("active"); });
    expect(takePlansOffer).toHaveBeenCalledTimes(2);
  } finally {
    spy.mockRestore();
  }
});

// A notification tap can reach the app before its return event: counted from that event, the
// visit began after the tap and the offer covered the screen it opened (review of #3163).
it("counts a tap that arrives before the return event as the visit's", async () => {
  mockStore.ready = true;
  mockProfileValidated = true;
  let change!: (state: "active" | "inactive" | "background") => void;
  const spy = jest.spyOn(AppState, "addEventListener").mockImplementation((_type, listener) => {
    change = listener;
    return { remove: jest.fn() };
  });
  const now = jest.spyOn(Date, "now").mockReturnValue(10_000);
  try {
    const open = jest.fn();
    let actions!: ReturnType<typeof useNavigationActions>;
    const wrapper = ({ children }: { children: React.ReactNode }) =>
      <NavigationActionsProvider path="/">{children}</NavigationActionsProvider>;
    await renderHook(() => {
      actions = useNavigationActions();
      useWelcomePlans({ user: freeUser, busy: false, usageReady: true, outOfCredit: false, open });
    }, { wrapper });
    open.mockClear();
    (takePlansOffer as jest.Mock).mockClear();
    now.mockReturnValue(20_000);
    await act(async () => { change("background"); });
    now.mockReturnValue(30_000);
    actions.external();
    now.mockReturnValue(31_000);
    await act(async () => { change("active"); });
    expect(takePlansOffer).not.toHaveBeenCalled();
    expect(open).not.toHaveBeenCalled();
  } finally {
    now.mockRestore();
    spy.mockRestore();
  }
});

// Review of #3163: an offer must not cover a screen a tap is opening, nor show while the app is away.
it.each([true, false])("offers nothing while a notification or file is moving the app (moving %s)", async (moving) => {
  mockProfileValidated = true;
  const open = jest.fn();
  let actions!: ReturnType<typeof useNavigationActions>;
  const wrapper = ({ children }: { children: React.ReactNode }) =>
    <NavigationActionsProvider path="/">{children}</NavigationActionsProvider>;
  await renderHook(() => {
    actions = useNavigationActions();
    useWelcomePlans({ user: freeUser, busy: false, usageReady: true, outOfCredit: false, open });
  }, { wrapper });
  // As PushNotificationBootstrap and OpenedDocumentBootstrap report a tap they act on.
  if (moving) actions.external();
  await act(async () => { setStoreReady(true); });
  if (moving) expect(takePlansOffer).not.toHaveBeenCalled();
  else expect(open).toHaveBeenCalledWith("nudge");
});

// Review of #3163: on a cold start from a push the plan, store and usage are known well after the
// tap's 600 ms hold, and the day's offer still covered the chat the tap opened.
it("offers nothing as the launch a notification opened becomes able to", async () => {
  mockProfileValidated = true;
  const open = jest.fn();
  let actions!: ReturnType<typeof useNavigationActions>;
  const now = jest.spyOn(Date, "now").mockReturnValue(10_000);
  const wrapper = ({ children }: { children: React.ReactNode }) =>
    <NavigationActionsProvider path="/">{children}</NavigationActionsProvider>;
  try {
    await renderHook(() => {
      actions = useNavigationActions();
      useWelcomePlans({ user: freeUser, busy: false, usageReady: true, outOfCredit: false, open });
    }, { wrapper });
    actions.external();
    now.mockReturnValue(12_000);
    await act(async () => { setStoreReady(true); });
    expect(takePlansOffer).not.toHaveBeenCalled();
    expect(open).not.toHaveBeenCalled();
  } finally {
    now.mockRestore();
  }
});

// The offer's prefs were read while a file or tap arrived: the sheet opened over the screen it
// moved to (review of #3163). The move is checked again as the offer is shown.
it("shows no offer read while a notification moved the app", async () => {
  mockStore.ready = true;
  mockProfileValidated = true;
  const open = jest.fn();
  let actions!: ReturnType<typeof useNavigationActions>;
  let present!: (offer: string) => boolean;
  const reading = new Promise<void>((resolve) => {
    (takePlansOffer as jest.Mock).mockImplementationOnce((_moment, _now, show) => {
      present = show;
      resolve();
      return new Promise(() => {});
    });
  });
  const wrapper = ({ children }: { children: React.ReactNode }) =>
    <NavigationActionsProvider path="/">{children}</NavigationActionsProvider>;
  await renderHook(() => {
    actions = useNavigationActions();
    useWelcomePlans({ user: freeUser, busy: false, usageReady: true, outOfCredit: false, open });
  }, { wrapper });
  await reading;
  const now = jest.spyOn(Date, "now").mockReturnValue(Date.now() + 1_000);
  try {
    actions.external();
    now.mockReturnValue(Date.now() + 1_000);
    expect(present("nudge")).toBe(false);
    expect(open).not.toHaveBeenCalled();
  } finally {
    now.mockRestore();
  }
});

it("offers nothing while the app is not in the foreground", async () => {
  mockStore.ready = true;
  mockProfileValidated = true;
  AppState.currentState = "background";
  const { open } = await mountHook(freeUser);
  expect(takePlansOffer).not.toHaveBeenCalled();
  expect(open).not.toHaveBeenCalled();
});

it("checks for an external arrival again after reading the offer", async () => {
  mockProfileValidated = true;
  const open = jest.fn();
  let actions!: ReturnType<typeof useNavigationActions>;
  const now = jest.spyOn(Date, "now").mockReturnValue(10_000);
  const wrapper = ({ children }: { children: React.ReactNode }) =>
    <NavigationActionsProvider path="/">{children}</NavigationActionsProvider>;
  try {
    await renderHook(() => {
      actions = useNavigationActions();
      useWelcomePlans({ user: freeUser, busy: false, usageReady: true, outOfCredit: false, open });
    }, { wrapper });
    let present!: (offer: "nudge") => boolean;
    jest.mocked(takePlansOffer).mockImplementationOnce(async (_moment, _now, show) => {
      present = show!;
      return null;
    });
    await act(async () => { setStoreReady(true); });
    actions.external();
    now.mockReturnValue(12_000);
    expect(present("nudge")).toBe(false);
    expect(open).not.toHaveBeenCalled();
  } finally {
    now.mockRestore();
  }
});
