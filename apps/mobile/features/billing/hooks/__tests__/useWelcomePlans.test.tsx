import { act, renderHook } from "@testing-library/react-native";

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
  takePlansOffer: jest.fn(async () => "nudge"),
}));

let mockWelcomePage = false;
jest.mock("@/ui/overlay/fullScreenOpen", () => ({ isWelcomePageOpen: () => mockWelcomePage }));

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
  expect(takePlansOffer).toHaveBeenCalledWith("open");
  expect(open).toHaveBeenCalledWith("nudge");
});

it("keeps the offer while a new account's tour is open", async () => {
  mockProfileValidated = true;
  mockStore.ready = true;
  mockWelcomePage = true;
  const { open } = await mountHook(freeUser);
  expect(takePlansOffer).not.toHaveBeenCalled();
  expect(open).not.toHaveBeenCalled();
  mockWelcomePage = false;
});

it("does not open the plans over a tour that opened while the offer was read", async () => {
  mockProfileValidated = true;
  mockStore.ready = true;
  let resolve!: (offer: "nudge") => void;
  jest.mocked(takePlansOffer).mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  const { open } = await mountHook(freeUser);
  mockWelcomePage = true;
  await act(async () => { resolve("nudge"); });
  mockWelcomePage = false;
  expect(open).not.toHaveBeenCalled();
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
  let resolve!: (offer: "nudge") => void;
  jest.mocked(takePlansOffer).mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  const { open, hook } = await mountHook(freeUser);
  await hook.rerender({ user: freeUser, outOfCredit: true });
  await act(async () => { resolve("nudge"); });
  expect(open).not.toHaveBeenCalled();
});

it("discards a pending automatic offer when a reply starts", async () => {
  mockProfileValidated = true;
  mockStore.ready = true;
  let resolve!: (offer: "nudge") => void;
  jest.mocked(takePlansOffer).mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  const open = jest.fn();
  const hook = await renderHook(({ busy }: { busy: boolean }) => useWelcomePlans({
    user: freeUser, busy, outOfCredit: false, usageReady: true, open,
  }), { initialProps: { busy: false } });
  await hook.rerender({ busy: true });
  await act(async () => { resolve("nudge"); });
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
