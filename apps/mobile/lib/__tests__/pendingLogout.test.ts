import { waitForPushRemoval } from "@/lib/auth/pushRemoval";
import {
  endServerSession,
  PENDING_LOGOUT_MAX_AGE_MS,
  resetPendingLogoutsForTest,
  retryPendingLogouts,
  watchPendingLogouts,
  type ServerLogout,
} from "@/lib/auth/pendingLogout";

const mockStore = new Map<string, string>();
/** Whether the server dealt with it; a number: not, and wait that many ms (a 429's Retry-After). */
const mockLogoutSession = jest.fn<Promise<boolean | number>, [string, string | null, string | null]>();
const mockGetToken = jest.fn<Promise<string | null>, []>();
let mockForeground: ((state: string) => void) | null = null;
let mockAnswered: (() => void) | null = null;

jest.mock("expo-secure-store", () => ({
  getItemAsync: jest.fn(async (key: string) => mockStore.get(key) ?? null),
  setItemAsync: jest.fn(async (key: string, value: string) => {
    mockStore.set(key, value);
  }),
  deleteItemAsync: jest.fn(async (key: string) => {
    mockStore.delete(key);
  }),
}));
jest.mock("@/lib/foregroundRefresh", () => ({
  onAppStateChange: (listener: (state: string) => void) => {
    mockForeground = listener;
    return () => {
      mockForeground = null;
    };
  },
}));
jest.mock("@/lib/api/connectionFailures", () => ({
  onConnectionAnswered: (listener: () => void) => {
    mockAnswered = listener;
    return () => {
      mockAnswered = null;
    };
  },
}));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));
jest.mock("@/lib/api/logout", () => ({
  logoutSession: async (...args: [string, string | null, string | null]) => {
    const answer = await mockLogoutSession(...args);
    return typeof answer === "number" ? { done: false, retryAfterMs: answer } : { done: answer, retryAfterMs: null };
  },
}));
jest.mock("@/lib/auth/session", () => ({ getToken: () => mockGetToken() }));

const KEY = "recall_pending_logouts_v1";
const LOGOUT_A: ServerLogout = { accessToken: "access-a", refreshToken: "refresh-a", pushToken: "Expo[phone]" };
const LOGOUT_B: ServerLogout = { accessToken: "access-b", refreshToken: "refresh-b", pushToken: null };

function owed(): string[] {
  const raw = mockStore.get(KEY);
  return raw ? (JSON.parse(raw) as ServerLogout[]).map((entry) => entry.accessToken) : [];
}

/** Lets every queued store operation and send settle (each store call waits for the launch's install check). */
async function flush(): Promise<void> {
  for (let i = 0; i < 3; i += 1) await new Promise<void>((resolve) => setImmediate(resolve));
}

beforeEach(() => {
  mockStore.clear();
  mockLogoutSession.mockReset();
  mockGetToken.mockReset().mockResolvedValue(null);
  mockForeground = null;
  mockAnswered = null;
  resetPendingLogoutsForTest();
});

describe("endServerSession", () => {
  it("orders the same device's next registration after an in-flight logout", async () => {
    const access = (sub: string, id: string) => "h." + btoa(JSON.stringify({ sub, id })) + ".s";
    let finish!: (done: boolean) => void;
    mockLogoutSession.mockImplementationOnce(() => new Promise<boolean>((resolve) => { finish = resolve; }));
    const logout = endServerSession(Promise.resolve({ ...LOGOUT_A, accessToken: access("a", "old") }));
    await flush();
    const registered = jest.fn();
    const registration = waitForPushRemoval(access("a", "new"), "Expo[phone]").then(registered);
    await waitForPushRemoval(access("b", "new"), "Expo[phone]");
    await waitForPushRemoval(access("a", "new"), "Expo[other]");
    expect(registered).not.toHaveBeenCalled();
    finish(true);
    await Promise.all([logout, registration]);
    expect(registered).toHaveBeenCalledTimes(1);
  });

  it.each(["a", "b"])("guards only a replacement session of the same account (%s)", async (account) => {
    const access = (sub: string, id: string) => "h." + btoa(JSON.stringify({ sub, id })) + ".s";
    const ending = access("a", "old");
    mockGetToken.mockResolvedValue(access(account, "new"));
    mockLogoutSession.mockResolvedValue(true);
    await endServerSession(Promise.resolve({ ...LOGOUT_A, accessToken: ending }));
    expect(mockLogoutSession).toHaveBeenCalledWith(ending, "refresh-a", account === "a" ? null : "Expo[phone]");
  });

  it("forgets the push registration when the store still holds the ending session", async () => {
    mockGetToken.mockResolvedValue("access-a");
    mockLogoutSession.mockResolvedValue(true);
    await endServerSession(Promise.resolve(LOGOUT_A));
    expect(mockLogoutSession).toHaveBeenCalledWith("access-a", "refresh-a", "Expo[phone]");
  });

  it("crosses the logout off once the server has it", async () => {
    mockLogoutSession.mockResolvedValue(true);
    await endServerSession(Promise.resolve(LOGOUT_A));
    expect(mockLogoutSession).toHaveBeenCalledWith("access-a", "refresh-a", "Expo[phone]");
    expect(owed()).toEqual([]);
  });

  it("keeps a logout the server did not hear (offline)", async () => {
    mockLogoutSession.mockResolvedValue(false);
    await endServerSession(Promise.resolve(LOGOUT_A));
    expect(owed()).toEqual(["access-a"]);
  });

  it("writes the logout down before it is sent, so a killed app still owes it", async () => {
    let seenWhileSending: string[] = [];
    mockLogoutSession.mockImplementation(async () => {
      seenWhileSending = owed();
      return true;
    });
    await endServerSession(Promise.resolve(LOGOUT_A));
    expect(seenWhileSending).toEqual(["access-a"]);
  });

  // The same account signed back in while its logout was being prepared: the logout forgot this
  // phone's push token, which the new session had just registered, and its notifications stopped
  // (review of #3197). The session is still ended; the token is left to the new one.
  it("leaves the push token to a sign-in that came while the logout was prepared", async () => {
    mockLogoutSession.mockResolvedValue(true);
    let prepared!: (logout: ServerLogout) => void;
    const ending = endServerSession(new Promise((resolve) => { prepared = resolve; }));
    mockGetToken.mockResolvedValue("access-a2");
    prepared(LOGOUT_A);
    await ending;
    expect(mockLogoutSession).toHaveBeenCalledWith("access-a", "refresh-a", null);
    expect(owed()).toEqual([]);
  });
});

describe("retryPendingLogouts", () => {
  async function owe(...logouts: ServerLogout[]): Promise<void> {
    mockLogoutSession.mockResolvedValue(false);
    for (const logout of logouts) await endServerSession(Promise.resolve(logout));
    mockLogoutSession.mockReset();
  }

  it("sends a signed-out phone's owed logout with its push token, read now when it was not known", async () => {
    await owe(LOGOUT_A, LOGOUT_B);
    mockLogoutSession.mockResolvedValue(true);
    await retryPendingLogouts(async () => "Expo[now]");
    expect(mockLogoutSession.mock.calls).toEqual([
      ["access-a", "refresh-a", "Expo[phone]"],
      ["access-b", "refresh-b", "Expo[now]"],
    ]);
    expect(owed()).toEqual([]);
  });

  it("sends no push token once someone has signed in again: the device's token is theirs", async () => {
    await owe(LOGOUT_A);
    mockGetToken.mockResolvedValue("access-new");
    mockLogoutSession.mockResolvedValue(true);
    await retryPendingLogouts(async () => "Expo[now]");
    expect(mockLogoutSession).toHaveBeenCalledWith("access-a", "refresh-a", null);
    expect(owed()).toEqual([]);
  });

  // The same account signed back in while a retry read this phone's push token, or between two
  // owed logouts: the retry had decided at its start, and forgot the token the new session had
  // just registered (review of #3197). Each send asks again once its token is read.
  it("sends no push token for a sign-in that lands while the retry reads it", async () => {
    await owe(LOGOUT_B);
    mockLogoutSession.mockResolvedValue(true);
    await retryPendingLogouts(async () => {
      mockGetToken.mockResolvedValue("access-new");
      return "Expo[now]";
    });
    expect(mockLogoutSession).toHaveBeenCalledWith("access-b", "refresh-b", null);
  });

  it("sends no push token for a sign-in that lands between two owed logouts", async () => {
    await owe(LOGOUT_A, LOGOUT_B);
    mockLogoutSession.mockImplementation(async () => {
      mockGetToken.mockResolvedValue("access-new");
      return true;
    });
    await retryPendingLogouts(async () => "Expo[now]");
    expect(mockLogoutSession.mock.calls).toEqual([
      ["access-a", "refresh-a", "Expo[phone]"],
      ["access-b", "refresh-b", null],
    ]);
  });

  it("stops at the first logout that does not reach the server and keeps the rest", async () => {
    await owe(LOGOUT_A, LOGOUT_B);
    mockLogoutSession.mockResolvedValue(false);
    await retryPendingLogouts(async () => null);
    expect(mockLogoutSession).toHaveBeenCalledTimes(1);
    expect(owed()).toEqual(["access-a", "access-b"]);
  });

  it("drops a logout older than the refresh token's life without sending it", async () => {
    const now = Date.now();
    const spy = jest.spyOn(Date, "now").mockReturnValue(now);
    await owe(LOGOUT_A);
    spy.mockReturnValue(now + PENDING_LOGOUT_MAX_AGE_MS + 1);
    await retryPendingLogouts(async () => null);
    spy.mockRestore();
    expect(mockLogoutSession).not.toHaveBeenCalled();
    expect(owed()).toEqual([]);
  });

  // A store that reads but cannot be written (a full Keychain) kept nothing of a new logout, so
  // one the server did not take was never sent again (review of #3197).
  it("sends again a logout the store could not write down", async () => {
    const { setItemAsync } = jest.requireMock("expo-secure-store") as { setItemAsync: jest.Mock };
    setItemAsync.mockRejectedValue(new Error("keychain full"));
    try {
      mockLogoutSession.mockResolvedValue(false);
      await endServerSession(Promise.resolve(LOGOUT_A));
      mockLogoutSession.mockReset().mockResolvedValue(true);
      await retryPendingLogouts(async () => null);
      expect(mockLogoutSession).toHaveBeenCalledWith("access-a", "refresh-a", "Expo[phone]");
    } finally {
      setItemAsync.mockImplementation(async (key: string, value: string) => {
        mockStore.set(key, value);
      });
    }
  });

  // Written before the phone's clock was set back, a logout looks queued in the future: it is
  // still owed, and was dropped unsent (review of #3197).
  it("sends a logout queued later than the clock now reads", async () => {
    mockStore.set(KEY, JSON.stringify([{ ...LOGOUT_A, queuedAt: Date.now() + 86_400_000 }]));
    mockLogoutSession.mockResolvedValue(true);
    await retryPendingLogouts(async () => null);
    expect(mockLogoutSession).toHaveBeenCalledWith("access-a", "refresh-a", "Expo[phone]");
    expect(owed()).toEqual([]);
  });

  it("ignores a record it cannot read", async () => {
    mockStore.set(KEY, "{not json");
    await retryPendingLogouts(async () => null);
    expect(mockLogoutSession).not.toHaveBeenCalled();
  });
});

describe("watchPendingLogouts", () => {
  it("retries on reconnect without another request or foreground transition", async () => {
    const { reportReconnected } = await import("@/lib/network/reconnectRefresh");
    jest.useFakeTimers({ doNotFake: ["nextTick", "setImmediate", "queueMicrotask"] });
    try {
      mockLogoutSession.mockResolvedValue(false);
      await endServerSession(Promise.resolve(LOGOUT_A));
      const stop = watchPendingLogouts(async () => null);
      await flush();
      mockLogoutSession.mockResolvedValue(true);
      reportReconnected();
      await jest.advanceTimersByTimeAsync(11_000);
      await flush();
      expect(owed()).toEqual([]);
      stop();
    } finally {
      jest.useRealTimers();
    }
  });

  it("retries at start, on a return to the app and when our API answers again", async () => {
    mockLogoutSession.mockResolvedValue(false);
    await endServerSession(Promise.resolve(LOGOUT_A));
    mockLogoutSession.mockClear();

    const stop = watchPendingLogouts(async () => null);
    await flush();
    expect(mockLogoutSession).toHaveBeenCalledTimes(1);

    mockForeground?.("background");
    await flush();
    expect(mockLogoutSession).toHaveBeenCalledTimes(1);
    mockForeground?.("active");
    await flush();
    expect(mockLogoutSession).toHaveBeenCalledTimes(2);
    expect(owed()).toEqual(["access-a"]);

    mockLogoutSession.mockResolvedValue(true);
    mockAnswered?.();
    await flush();
    expect(mockLogoutSession).toHaveBeenCalledTimes(3);
    expect(owed()).toEqual([]);

    // Nothing owed: a later return reads nothing and sends nothing.
    mockForeground?.("active");
    mockAnswered?.();
    await flush();
    expect(mockLogoutSession).toHaveBeenCalledTimes(3);
    stop();
    expect(mockForeground).toBeNull();
    expect(mockAnswered).toBeNull();
  });

  // A logout the server limited (429) was sent again with every answer from our API, keeping
  // the limit full (review of #3197): it waits out the server's Retry-After.
  it("sends a limited logout again only once its Retry-After has passed", async () => {
    jest.useFakeTimers({ now: 1_000_000, doNotFake: ["nextTick", "setImmediate", "queueMicrotask"] });
    try {
      mockLogoutSession.mockResolvedValue(60_000);
      await endServerSession(Promise.resolve(LOGOUT_A));
      mockLogoutSession.mockClear();
      const stop = watchPendingLogouts(async () => null);
      mockAnswered?.();
      mockForeground?.("active");
      await flush();
      expect(mockLogoutSession).not.toHaveBeenCalled();
      jest.setSystemTime(1_000_000 + 60_000);
      mockLogoutSession.mockResolvedValue(true);
      mockAnswered?.();
      await flush();
      expect(mockLogoutSession).toHaveBeenCalledTimes(1);
      expect(owed()).toEqual([]);
      stop();
    } finally {
      jest.useRealTimers();
    }
  });

  // A clock set back a day would have held the logout, and its push token, for that day
  // (review of #3197): a clock moved back ends the wait.
  it("sends a limited logout again once the phone's clock is set back", async () => {
    jest.useFakeTimers({ now: 1_000_000, doNotFake: ["nextTick", "setImmediate", "queueMicrotask"] });
    try {
      mockLogoutSession.mockResolvedValue(60_000);
      await endServerSession(Promise.resolve(LOGOUT_A));
      mockLogoutSession.mockClear();
      mockLogoutSession.mockResolvedValue(true);
      const stop = watchPendingLogouts(async () => null);
      await flush();
      expect(mockLogoutSession).not.toHaveBeenCalled();
      jest.setSystemTime(1_000_000 - 24 * 3_600_000);
      mockAnswered?.();
      await flush();
      expect(mockLogoutSession).toHaveBeenCalledTimes(1);
      stop();
    } finally {
      jest.useRealTimers();
    }
  });
});

// A launch in the background before the first unlock: the Keychain cannot be read yet. That
// says nothing about what is owed, so the return to the app reads it again and sends it.
it("reads again on a return to the app when the store could not be read at start", async () => {
  mockStore.set(KEY, JSON.stringify([{ ...LOGOUT_A, queuedAt: Date.now() }]));
  const store = jest.requireMock<{ getItemAsync: jest.Mock }>("expo-secure-store");
  store.getItemAsync.mockRejectedValueOnce(new Error("errSecInteractionNotAllowed"));
  mockLogoutSession.mockResolvedValue(true);

  const stop = watchPendingLogouts(async () => null);
  await flush();
  expect(mockLogoutSession).not.toHaveBeenCalled();
  expect(owed()).toEqual(["access-a"]);

  mockForeground?.("active");
  await flush();
  expect(mockLogoutSession).toHaveBeenCalledWith("access-a", "refresh-a", "Expo[phone]");
  expect(owed()).toEqual([]);
  stop();
});

// The store could not be read when a second sign-out came (the Keychain locked): writing the new
// logout alone would replace the one already owed. Both are kept and both are sent.
it("keeps a logout already owed when the store cannot be read as another is written", async () => {
  mockStore.set(KEY, JSON.stringify([{ ...LOGOUT_A, queuedAt: Date.now() }]));
  const store = jest.requireMock<{ getItemAsync: jest.Mock }>("expo-secure-store");
  store.getItemAsync.mockRejectedValueOnce(new Error("errSecInteractionNotAllowed"));
  mockLogoutSession.mockResolvedValue(false);

  await endServerSession(Promise.resolve(LOGOUT_B));
  expect(owed()).toEqual(["access-a"]);

  mockLogoutSession.mockResolvedValue(true);
  await retryPendingLogouts(async () => null);
  expect(mockLogoutSession).toHaveBeenCalledWith("access-a", "refresh-a", "Expo[phone]");
  expect(mockLogoutSession).toHaveBeenCalledWith("access-b", "refresh-b", null);
  expect(owed()).toEqual([]);
});

it("writes a logout kept while the store was unreadable once the store reads again", async () => {
  mockStore.set(KEY, JSON.stringify([{ ...LOGOUT_A, queuedAt: Date.now() }]));
  const store = jest.requireMock<{ getItemAsync: jest.Mock }>("expo-secure-store");
  store.getItemAsync.mockRejectedValueOnce(new Error("errSecInteractionNotAllowed"));
  mockLogoutSession.mockResolvedValue(false);

  await endServerSession(Promise.resolve(LOGOUT_B));
  await retryPendingLogouts(async () => null);
  expect(owed()).toEqual(["access-a", "access-b"]);
});
