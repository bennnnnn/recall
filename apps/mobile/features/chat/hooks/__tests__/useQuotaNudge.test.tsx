import { act, renderHook } from "@testing-library/react-native";

import { useQuotaNudge } from "@/features/chat/hooks/useQuotaNudge";
import { resetQuotaNudgeDismissal } from "@/features/chat/model/quotaNudgeDismissal";
import { fetchTodayUsage } from "@/lib/cache/usageCache";
import type { Usage } from "@/lib/api";

jest.mock("@/lib/cache/usageCache", () => ({ fetchTodayUsage: jest.fn() }));
// The shared mock's `t`, with the plural count said after the key: the banner's line is a
// plural, and a count left out would show the bare key in every language.
jest.mock("react-i18next", () => {
  const t = (key: string, options?: { count?: number }) =>
    typeof options?.count === "number" ? `${key} ${options.count}` : key;
  const i18n = { language: "en", resolvedLanguage: "en" };
  return { useTranslation: () => ({ t, i18n, ready: true }) };
});
// One object per account, as the provider keeps it.
const mockGetToken = () => "token";
const mockSessions = {
  a: { account: "user-a:0", getToken: mockGetToken },
  b: { account: "user-b:0", getToken: mockGetToken },
};
let mockSession: { account: string | null; getToken: () => string | null } = mockSessions.a;
jest.mock("@/contexts/accountSession", () => ({
  useAccountSession: () => mockSession,
}));
// The launch cache paints every plan as free until /auth/me answers.
let mockProfileValidated = true;
const mockRefreshUser = jest.fn(() => Promise.resolve());
// A token refresh renews AuthContext's refreshUser: each render may hand a new one.
let mockRefreshFn: () => Promise<void> = mockRefreshUser;
jest.mock("@/contexts/AuthContext", () => ({
  useAuthOptional: () => ({ profileValidated: mockProfileValidated, refreshUser: mockRefreshFn }),
}));

const fetchUsage = fetchTodayUsage as jest.Mock;

function usage(used: number, limit = 100_000): Usage {
  return {
    date: "2026-10-21",
    used_tokens: used,
    daily_limit: limit,
    remaining: limit - used,
  };
}

async function setup(isPaid = false) {
  const view = await renderHook(({ paid }: { paid: boolean }) => useQuotaNudge({ isPaid: paid }), {
    initialProps: { paid: isPaid },
  });
  await act(async () => {});
  return view;
}

beforeEach(() => {
  fetchUsage.mockReset();
  fetchUsage.mockResolvedValue(usage(50_000));
  mockSession = mockSessions.a;
  mockProfileValidated = true;
  mockRefreshUser.mockClear();
  mockRefreshFn = mockRefreshUser;
  resetQuotaNudgeDismissal();
});

it("reads today's usage once, then takes each turn's usage without a request", async () => {
  const { result } = await setup();
  expect(fetchUsage).toHaveBeenCalledTimes(1);
  expect(fetchUsage).toHaveBeenCalledWith("user-a:0", "token");
  expect(result.current).toMatchObject({ show: false, usedPct: 50 });

  await act(async () => { result.current.applyTurnUsage({ used_tokens: 79_000, daily_limit: 100_000 }); });
  expect(result.current).toMatchObject({ show: false, usedPct: 79 });
  await act(async () => { result.current.applyTurnUsage({ used_tokens: 81_000, daily_limit: 100_000 }); });
  expect(result.current).toMatchObject({ show: true, usedPct: 81 });
  // Over the limit still reads as 100%.
  await act(async () => { result.current.applyTurnUsage({ used_tokens: 120_000, daily_limit: 100_000 }); });
  expect(result.current.usedPct).toBe(100);
  expect(fetchUsage).toHaveBeenCalledTimes(1);
});

it("shows from the first read, and not again once dismissed today", async () => {
  fetchUsage.mockResolvedValue(usage(90_000));
  const { result } = await setup();
  expect(result.current).toMatchObject({ show: true, usedPct: 90 });
  await act(async () => { result.current.dismiss(); });
  expect(result.current.show).toBe(false);
  await act(async () => { result.current.applyTurnUsage({ used_tokens: 95_000, daily_limit: 100_000 }); });
  expect(result.current).toMatchObject({ show: false, usedPct: 95 });
});

it("reads again for another account", async () => {
  const { rerender } = await setup();
  mockSession = mockSessions.b;
  await act(async () => { await rerender({ paid: false }); });
  expect(fetchUsage).toHaveBeenCalledTimes(2);
  expect(fetchUsage).toHaveBeenLastCalledWith("user-b:0", "token");
});

it("does not reuse initial-usage readiness for another account", async () => {
  const { result, rerender } = await setup();
  expect(result.current.usageReady).toBe(true);
  let resolve!: (usage: Usage) => void;
  fetchUsage.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  mockSession = mockSessions.b;
  await rerender({ paid: false });
  expect(result.current.usageReady).toBe(false);
  await act(async () => { resolve(usage(1_000)); });
  expect(result.current.usageReady).toBe(true);
});

it("waits for the server's plan before reading today's usage", async () => {
  // A paid plan painted from the launch cache must not read usage, nor show from a turn.
  mockProfileValidated = false;
  const { result, rerender } = await setup();
  expect(fetchUsage).not.toHaveBeenCalled();
  await act(async () => { result.current.applyTurnUsage({ used_tokens: 99_000, daily_limit: 100_000 }); });
  expect(result.current).toMatchObject({ show: false, usedPct: 0 });

  mockProfileValidated = true;
  await act(async () => { await rerender({ paid: false }); });
  expect(fetchUsage).toHaveBeenCalledTimes(1);
});

it("never reads or shows for a paid plan", async () => {
  const { result } = await setup(true);
  expect(fetchUsage).not.toHaveBeenCalled();
  await act(async () => { result.current.applyTurnUsage({ used_tokens: 99_000, daily_limit: 100_000 }); });
  expect(result.current).toMatchObject({ show: false, usedPct: 0 });
});

it("does nothing signed out", async () => {
  mockSession = { account: null, getToken: () => null };
  const { result } = await setup();
  expect(fetchUsage).not.toHaveBeenCalled();
  await act(async () => { result.current.applyTurnUsage({ used_tokens: 99_000, daily_limit: 100_000 }); });
  expect(result.current.show).toBe(false);
});

describe("out of messages for today", () => {
  const messages = (used: number, total = 10): Usage => ({ ...usage(1_000), messages_used: used, daily_messages: total });

  // The owner, 2026-12-14: used up is said in the chat (`ChatQuotaReply`), never the banner.
  it("turns Send off once a free plan's messages are used, and says so in the chat, not the banner", async () => {
    fetchUsage.mockResolvedValue(messages(10));
    const { result } = await setup();
    expect(result.current.outOfMessages).toBe(true);
    expect(result.current.show).toBe(false);
    // The in-chat line says the messages are used up and when they come back, never "0 left".
    expect(result.current.outLabel).toBe("chat.quota_exceeded_free");
  });

  // Review of #3167: the day's tokens spent with messages left, Settings said used up while the
  // banner said "2 left" and Send stayed on until the server refused the turn.
  it("turns Send off when the day's tokens are spent with messages left, saying the day's limit", async () => {
    fetchUsage.mockResolvedValue({ ...messages(8), used_tokens: 100_000, remaining: 0 });
    const { result } = await setup();
    expect(result.current.outOfMessages).toBe(true);
    expect(result.current.show).toBe(false);
    expect(result.current.outLabel).toBe("chat.quota_exceeded_pro");
  });

  it("turns Send off when a turn's usage spends the day's tokens", async () => {
    fetchUsage.mockResolvedValue(messages(7));
    const { result } = await setup();
    expect(result.current.outOfMessages).toBe(false);
    await act(async () => {
      result.current.applyTurnUsage({ used_tokens: 100_000, daily_limit: 100_000, messages_used: 8, daily_messages: 10 });
    });
    expect(result.current.outOfMessages).toBe(true);
    expect(result.current.outLabel).toBe("chat.quota_exceeded_pro");
  });

  // Review of #3167: another turn's reservation clipped this one at the limit; when it settles
  // and hands tokens back, a later turn's usage turns Send back on.
  it("turns Send back on when a later turn's usage has tokens left", async () => {
    fetchUsage.mockResolvedValue(messages(7));
    const { result } = await setup();
    await act(async () => {
      result.current.applyTurnUsage({ used_tokens: 100_000, daily_limit: 100_000, messages_used: 8, daily_messages: 10 });
    });
    expect(result.current.outOfMessages).toBe(true);
    await act(async () => {
      result.current.applyTurnUsage({ used_tokens: 90_000, daily_limit: 100_000, messages_used: 8, daily_messages: 10 });
    });
    expect(result.current.outOfMessages).toBe(false);
  });

  it("is not out with tokens left, nor once the plan moves up to paid", async () => {
    fetchUsage.mockResolvedValue({ ...messages(8), used_tokens: 99_000, remaining: 1_000 });
    const view = await setup();
    expect(view.result.current.outOfMessages).toBe(false);
    await act(async () => {
      view.result.current.applyTurnUsage({ used_tokens: 100_000, daily_limit: 100_000, messages_used: 8, daily_messages: 10 });
    });
    expect(view.result.current.outOfMessages).toBe(true);
    await act(async () => { view.rerender({ paid: true }); });
    expect(view.result.current.outOfMessages).toBe(false);
  });

  it("counts the messages left, not those used", async () => {
    fetchUsage.mockResolvedValue(messages(7));
    const { result } = await setup();
    await act(async () => {});
    expect(result.current.label).toBe("chat.quota_nudge_messages 3");
  });

  it("is not out while messages are left, and never for a paid plan", async () => {
    fetchUsage.mockResolvedValue(messages(9));
    expect((await setup()).result.current.outOfMessages).toBe(false);
    fetchUsage.mockResolvedValue(messages(10));
    expect((await setup(true)).result.current.outOfMessages).toBe(false);
  });

  it("turns Send off after a send the server refused for the day, even before a count", async () => {
    fetchUsage.mockResolvedValue(null);
    const { result } = await setup();
    expect(result.current.outOfMessages).toBe(false);
    await act(async () => { result.current.markRefusedDay(); });
    expect(result.current.outOfMessages).toBe(true);
    expect(result.current.outLabel).toBe("chat.quota_exceeded_pro");
  });

  it("turns Send off after a refusal on a plan the phone holds as paid, and reads the plan again", async () => {
    // Live, 2026-12-04: a Pro that lapsed on another device stayed Pro here, and every send
    // went into a refusal with no reply.
    const view = await renderHook(
      ({ paid, refused }: { paid: boolean; refused: boolean }) =>
        useQuotaNudge({ isPaid: paid, chatError: refused ? { outOfMessages: true } : null }),
      { initialProps: { paid: true, refused: false } },
    );
    await act(async () => {});
    expect(view.result.current.outOfMessages).toBe(false);

    await act(async () => { view.rerender({ paid: true, refused: true }); });
    expect(view.result.current.outOfMessages).toBe(true);
    expect(view.result.current.outLabel).toBe("chat.quota_exceeded_pro");
    expect(mockRefreshUser).toHaveBeenCalledTimes(1);

    // The server's plan read back as Free: still off. Nothing said the count ran out, so the
    // line says the day's limit, never "your free messages are used up" (review of #3069).
    fetchUsage.mockResolvedValue(null);
    await act(async () => { view.rerender({ paid: false, refused: true }); });
    expect(view.result.current.outOfMessages).toBe(true);
    expect(view.result.current.outLabel).toBe("chat.quota_exceeded_pro");
  });

  it("turns Send back on when the plan moves up to paid after a refusal, and its banner goes", async () => {
    fetchUsage.mockResolvedValue(null);
    const dismissChatError = jest.fn();
    const view = await renderHook(
      ({ paid }: { paid: boolean }) =>
        useQuotaNudge({ isPaid: paid, chatError: { kind: "quota", outOfMessages: true }, dismissChatError }),
      { initialProps: { paid: false } },
    );
    await act(async () => {});
    expect(view.result.current.outOfMessages).toBe(true);
    await act(async () => { view.rerender({ paid: true }); });
    expect(view.result.current.outOfMessages).toBe(false);
    expect(dismissChatError).toHaveBeenCalledTimes(1);
  });

  // Review of #2835: an account's spend ceiling rewrote "6 of 10 left" as "0 of 10 left".
  it("spends no message count on a refusal for the account's spend ceiling", async () => {
    fetchUsage.mockResolvedValue(messages(4));
    const view = await renderHook(
      ({ refused }: { refused: boolean }) =>
        useQuotaNudge({ isPaid: false, chatError: refused ? { kind: "notice", outOfMessages: true } : null }),
      { initialProps: { refused: false } },
    );
    await act(async () => {});
    await act(async () => { view.rerender({ refused: true }); });
    expect(view.result.current.outOfMessages).toBe(true);
    // Messages are left: the line says the day's limit, not that they are used up (review of #3069).
    expect(view.result.current.outLabel).toBe("chat.quota_exceeded_pro");
    expect(view.result.current.show).toBe(false);
  });

  // A picture's card refused for the account's own ceiling left Send on: each send after it
  // was refused again. It marks the day as a send refused there does, with the same count.
  it.each([false, true])("turns Send off for a refusal said outside the chat's error (paid %p)", async (isPaid) => {
    fetchUsage.mockResolvedValue(messages(4));
    const marked = await setup(isPaid);
    const refused = await renderHook(
      ({ out }: { out: boolean }) =>
        useQuotaNudge({ isPaid, chatError: out ? { kind: "notice", outOfMessages: true } : null }),
      { initialProps: { out: false } },
    );
    await act(async () => {});
    mockRefreshUser.mockClear();
    await act(async () => { marked.result.current.markRefusedDay(); });
    await act(async () => { refused.rerender({ out: true }); });
    expect(marked.result.current.outOfMessages).toBe(true);
    expect(mockRefreshUser).toHaveBeenCalledTimes(2);
    expect(marked.result.current.outLabel).toBe(refused.result.current.outLabel);
    expect(marked.result.current.show).toBe(false);
  });

  it("keeps messages left on an ambiguous token-or-message quota refusal", async () => {
    fetchUsage.mockResolvedValue(messages(4));
    const view = await renderHook(
      ({ refused }: { refused: boolean }) =>
        useQuotaNudge({ isPaid: false, chatError: refused ? { kind: "quota", outOfMessages: true } : null }),
      { initialProps: { refused: false } },
    );
    await act(async () => {});
    await act(async () => { view.rerender({ refused: true }); });
    expect(view.result.current.label).toBe("chat.quota_nudge_messages 6");
    expect(view.result.current.outLabel).toBe("chat.quota_exceeded_pro");
    expect(view.result.current.outOfMessages).toBe(true);
    await act(async () => { view.result.current.applyTurnUsage({ used_tokens: 1_000, daily_limit: 100_000, messages_used: 10, daily_messages: 10 }); });
    expect(view.result.current.outLabel).toBe("chat.quota_exceeded_free");
  });

  // Review 2026-12-04: the refusal's error still up the next morning, and a token refresh
  // renewing refreshUser, marked the fresh day out: Send stayed off with 10 messages left.
  it("counts a refusal once: the same error still up the next day leaves that day's Send on", async () => {
    jest.useFakeTimers({ now: new Date("2026-11-24T23:00:00Z") });
    try {
      fetchUsage.mockResolvedValue(null);
      const dismiss = jest.fn();
      const view = await renderHook(
        ({ paid }: { paid: boolean }) =>
          useQuotaNudge({ isPaid: paid, chatError: { outOfMessages: true }, dismissChatError: dismiss }),
        { initialProps: { paid: false } },
      );
      await act(async () => {});
      expect(view.result.current.outOfMessages).toBe(true);
      expect(mockRefreshUser).toHaveBeenCalledTimes(1);

      // Past midnight: Send is back, and the refusal's banner goes with the limit.
      await act(async () => { jest.advanceTimersByTime(2 * 60 * 60_000); });
      expect(view.result.current.outOfMessages).toBe(false);
      expect(dismiss).toHaveBeenCalled();

      // A token refresh hands a new refreshUser while the same error is still up: nothing.
      mockRefreshFn = jest.fn(() => Promise.resolve());
      await act(async () => { view.rerender({ paid: false }); });
      expect(view.result.current.outOfMessages).toBe(false);
      expect(mockRefreshFn).not.toHaveBeenCalled();
    } finally {
      jest.useRealTimers();
    }
  });

  it("turns Send back on at the next UTC midnight with the chat left open, and reads the new day", async () => {
    jest.useFakeTimers({ now: new Date("2026-11-24T23:59:00Z") });
    try {
      fetchUsage.mockResolvedValue(messages(10));
      const { result } = await setup();
      expect(result.current.outOfMessages).toBe(true);
      fetchUsage.mockResolvedValue(messages(0));
      // Nothing re-renders the screen: the midnight timer alone turns Send back on.
      await act(async () => {
        jest.advanceTimersByTime(2 * 60_000);
      });
      expect(result.current.outOfMessages).toBe(false);
      expect(fetchUsage).toHaveBeenLastCalledWith("user-a:0", "token", { force: true });
      expect(result.current.show).toBe(false);
    } finally {
      jest.useRealTimers();
    }
  });
});
