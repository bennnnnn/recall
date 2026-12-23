import {
  endServerSession,
  PENDING_LOGOUT_MAX_AGE_MS,
  PUSH_TOKEN_READ_MS,
  pushTokenWithin,
  resetPendingLogoutsForTest,
  retryPendingLogouts,
  watchPendingLogouts,
  type ServerLogout,
} from "@/lib/auth/pendingLogout";

jest.mock("react-native", () => ({ AppState: { currentState: "active" } }));

const mockStore = new Map<string, string>();
const mockLogoutSession = jest.fn<Promise<boolean>, [string, string | null, string | null]>();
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
jest.mock("@/lib/api/client", () => ({
  logoutSession: (...args: [string, string | null, string | null]) => mockLogoutSession(...args),
}));
/** Whoever signs in meanwhile: the queue never asks (the server keeps a later sign-in's
 * registration, account/lifecycle.py), and these stand ready in case it ever did. */
let mockHasSession = false;
/** Moves on every sign-in begun, a cancelled one included (AuthContext's invalidateSession). */
let mockGeneration = 1;
jest.mock("@/lib/auth/session", () => ({
  hasSessionToken: () => mockHasSession,
  getSessionGeneration: () => mockGeneration,
  getToken: () => mockGetToken(),
}));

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
  mockHasSession = false;
  resetPendingLogoutsForTest();
});

describe("endServerSession", () => {
  it("retries a failed secure write before releasing the credentials, then recovers on restart", async () => {
    const store = jest.requireMock<{ setItemAsync: jest.Mock }>("expo-secure-store");
    store.setItemAsync.mockRejectedValueOnce(new Error("locked"));
    mockLogoutSession.mockResolvedValueOnce(false);
    const queued = jest.fn(() => { expect(owed()).toEqual(["access-b"]); });
    await endServerSession(Promise.resolve(LOGOUT_B), { queued, read: async () => null });
    expect(queued).toHaveBeenCalledTimes(1);
    resetPendingLogoutsForTest();
    mockLogoutSession.mockResolvedValueOnce(true);
    await retryPendingLogouts(async () => null);
    expect(mockLogoutSession).toHaveBeenCalledTimes(2);
    expect(owed()).toEqual([]);
  });

  it("does not release credentials on both persistent storage failure and offline delivery", async () => {
    const store = jest.requireMock<{ setItemAsync: jest.Mock }>("expo-secure-store");
    store.setItemAsync.mockRejectedValueOnce(new Error("locked")).mockRejectedValueOnce(new Error("locked"));
    mockLogoutSession.mockResolvedValueOnce(false);
    const queued = jest.fn();
    await expect(endServerSession(Promise.resolve(LOGOUT_B), { queued, read: async () => null })).rejects.toThrow();
    expect(mockLogoutSession).toHaveBeenCalledWith(LOGOUT_B.accessToken, LOGOUT_B.refreshToken, null, true);
    expect(queued).not.toHaveBeenCalled();
  });

  it("stores the logout before a stalled push read and retains the token if sending fails", async () => {
    let finish!: (value: string) => void;
    const queued = jest.fn();
    const waiting = new Promise<string>((resolve) => { finish = resolve; });
    mockLogoutSession.mockResolvedValueOnce(false);
    const sending = endServerSession(Promise.resolve(LOGOUT_B), { read: () => waiting, queued });
    await flush();
    expect(queued).toHaveBeenCalledTimes(1);
    expect(owed()).toEqual(["access-b"]);
    expect(JSON.parse(mockStore.get(KEY)!)[0].pushToken).toBeNull();
    expect(mockLogoutSession).not.toHaveBeenCalled();
    finish("Expo[ready]");
    await sending;
    expect(JSON.parse(mockStore.get(KEY)!)[0].pushToken).toBe("Expo[ready]");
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

  it("sends the push token even once someone has signed in again: the server keeps their registration", async () => {
    await owe(LOGOUT_A);
    mockGetToken.mockResolvedValue("access-new");
    mockHasSession = true;
    mockLogoutSession.mockResolvedValue(true);
    await retryPendingLogouts(async () => "Expo[now]");
    expect(mockLogoutSession).toHaveBeenCalledWith("access-a", "refresh-a", "Expo[phone]");
    expect(owed()).toEqual([]);
  });

  it("stops at the first logout that does not reach the server and keeps the rest", async () => {
    await owe(LOGOUT_A, LOGOUT_B);
    mockLogoutSession.mockResolvedValue(false);
    await retryPendingLogouts(async () => null);
    expect(mockLogoutSession).toHaveBeenCalledTimes(1);
    expect(owed()).toEqual(["access-a", "access-b"]);
  });

  it("retries an offline logout after the phone clock moves backward", async () => {
    await owe(LOGOUT_A);
    const clock = jest.spyOn(Date, "now").mockReturnValue(Date.now() - 3_600_000);
    try {
      mockLogoutSession.mockResolvedValue(true);
      await retryPendingLogouts(async () => null);
      expect(mockLogoutSession).toHaveBeenCalledWith("access-a", "refresh-a", "Expo[phone]");
      expect(owed()).toEqual([]);
    } finally {
      clock.mockRestore();
    }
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

  it("ignores a record it cannot read", async () => {
    mockStore.set(KEY, "{not json");
    await retryPendingLogouts(async () => null);
    expect(mockLogoutSession).not.toHaveBeenCalled();
  });
});

describe("watchPendingLogouts", () => {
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

it("recovers on the update screen without another API caller or foreground transition", async () => {
  jest.useFakeTimers();
  const stop = watchPendingLogouts(async () => null);
  try {
    await jest.advanceTimersByTimeAsync(0);
    mockLogoutSession.mockResolvedValueOnce(false).mockResolvedValueOnce(false).mockResolvedValue(true);
    await endServerSession(Promise.resolve(LOGOUT_A));
    await jest.advanceTimersByTimeAsync(4999);
    expect(mockLogoutSession).toHaveBeenCalledTimes(1);
    await jest.advanceTimersByTimeAsync(1);
    expect(mockLogoutSession).toHaveBeenCalledTimes(2);
    await jest.advanceTimersByTimeAsync(10_000);
    expect(owed()).toEqual([]);
    await jest.advanceTimersByTimeAsync(120_000);
    expect(mockLogoutSession).toHaveBeenCalledTimes(3);
    expect(jest.getTimerCount()).toBe(0);
  } finally {
    stop();
    jest.useRealTimers();
  }
});

it("pauses timed retries offscreen and cancels them on disposal", async () => {
  jest.useFakeTimers();
  mockLogoutSession.mockResolvedValue(false);
  const stop = watchPendingLogouts(async () => null);
  try {
    await jest.advanceTimersByTimeAsync(0);
    await endServerSession(Promise.resolve(LOGOUT_A));
    mockForeground?.("background");
    await jest.advanceTimersByTimeAsync(120_000);
    expect(mockLogoutSession).toHaveBeenCalledTimes(1);
    mockForeground?.("active");
    await jest.advanceTimersByTimeAsync(0);
    expect(mockLogoutSession).toHaveBeenCalledTimes(2);
    stop();
    await jest.advanceTimersByTimeAsync(120_000);
    expect(mockLogoutSession).toHaveBeenCalledTimes(2);
  } finally {
    stop();
    jest.useRealTimers();
  }
});

it("keeps retrying on the update screen when the store could not be read, until it can", async () => {
  jest.useFakeTimers();
  mockStore.set(KEY, JSON.stringify([{ ...LOGOUT_A, queuedAt: Date.now() }]));
  const store = jest.requireMock<{ getItemAsync: jest.Mock }>("expo-secure-store");
  store.getItemAsync.mockRejectedValueOnce(new Error("errSecInteractionNotAllowed"));
  mockLogoutSession.mockResolvedValue(true);
  const stop = watchPendingLogouts(async () => null);
  try {
    await jest.advanceTimersByTimeAsync(0);
    expect(mockLogoutSession).not.toHaveBeenCalled();
    // No return to the app and no API answer: the watcher's own timer reads the store again.
    await jest.advanceTimersByTimeAsync(5000);
    expect(mockLogoutSession).toHaveBeenCalledWith("access-a", "refresh-a", "Expo[phone]");
    expect(owed()).toEqual([]);
    await jest.advanceTimersByTimeAsync(120_000);
    expect(mockLogoutSession).toHaveBeenCalledTimes(1);
    expect(jest.getTimerCount()).toBe(0);
  } finally {
    stop();
    jest.useRealTimers();
  }
});

it("backs off while the store stays unreadable", async () => {
  jest.useFakeTimers();
  const store = jest.requireMock<{ getItemAsync: jest.Mock }>("expo-secure-store");
  store.getItemAsync.mockRejectedValue(new Error("errSecInteractionNotAllowed"));
  const reads = () => store.getItemAsync.mock.calls.filter(([key]) => key === KEY).length;
  const before = reads();
  const stop = watchPendingLogouts(async () => null);
  try {
    // Reads at 0 s, then 5, 15, 35 and 75 s: each wait twice the last.
    await jest.advanceTimersByTimeAsync(75_000);
    expect(reads() - before).toBe(5);
  } finally {
    stop();
    jest.useRealTimers();
    store.getItemAsync.mockImplementation(async (key: string) => mockStore.get(key) ?? null);
  }
});

it.each([true, false])("keeps earlier logouts across a locked enqueue, immediate success %s", async (ok) => {
  mockLogoutSession.mockResolvedValueOnce(false).mockResolvedValueOnce(ok).mockResolvedValue(true);
  await endServerSession(Promise.resolve(LOGOUT_A));
  const store = jest.requireMock<{ getItemAsync: jest.Mock }>("expo-secure-store");
  store.getItemAsync.mockRejectedValueOnce(new Error("locked"));
  await endServerSession(Promise.resolve(LOGOUT_B));
  expect(owed()).toContain("access-a");
  mockLogoutSession.mockClear();
  await retryPendingLogouts(async () => null);
  expect(mockLogoutSession.mock.calls.map(([access]) => access)).toEqual(ok ? ["access-a"] : ["access-a", "access-b"]);
  expect(owed()).toEqual([]);
});

// #3149 review: a phone-side guess at who owns the token (signed in now? the same session?)
// lost the removal on a store that could not answer, a cancelled sign-in or an account that
// never registered. The server decides instead (it removes only the logout's own session's
// registration), so the token always goes, whoever signs in while it is read or sent.
it("hands the server this device's token whoever signs in meanwhile", async () => {
  mockLogoutSession.mockResolvedValue(false);
  for (const entry of [LOGOUT_B, LOGOUT_A]) await endServerSession(Promise.resolve(entry));
  mockLogoutSession.mockClear().mockResolvedValue(true);
  await retryPendingLogouts(async () => {
    mockHasSession = true;
    mockGetToken.mockResolvedValue("access-new");
    return "Expo[now]";
  });
  expect(mockLogoutSession.mock.calls).toEqual([
    ["access-b", "refresh-b", "Expo[now]"],
    ["access-a", "refresh-a", "Expo[phone]"],
  ]);
  expect(owed()).toEqual([]);

  let release!: (entry: ServerLogout) => void;
  const signOut = endServerSession(new Promise((resolve) => { release = resolve; }));
  release(LOGOUT_A);
  await signOut;
  expect(mockLogoutSession).toHaveBeenLastCalledWith("access-a", "refresh-a", "Expo[phone]");
});

// A sign-in that was started and cancelled (or failed) fences the session but saves none and
// registers nothing: the signed-out account's push token must still come off the server.
it("keeps push removal after a cancelled sign-in, at sign-out and on a retry", async () => {
  mockLogoutSession.mockResolvedValueOnce(false).mockResolvedValue(true);
  await endServerSession(Promise.resolve(LOGOUT_B));
  let release!: (entry: ServerLogout) => void;
  const signOutA = endServerSession(new Promise((resolve) => { release = resolve; }));
  mockGeneration++; // a sign-in begun and cancelled while A's token was read
  release(LOGOUT_A);
  await signOutA;
  expect(mockLogoutSession).toHaveBeenLastCalledWith("access-a", "refresh-a", "Expo[phone]");
  await retryPendingLogouts(async () => {
    mockGeneration++; // and another during the retry's read
    return "Expo[now]";
  });
  expect(mockLogoutSession).toHaveBeenLastCalledWith("access-b", "refresh-b", "Expo[now]");
  expect(owed()).toEqual([]);
});

it("does not wait for good on a push token read that never answers", async () => {
  jest.useFakeTimers();
  try {
    mockLogoutSession.mockResolvedValueOnce(false).mockResolvedValue(true);
    await endServerSession(Promise.resolve(LOGOUT_B));
    let late!: (token: string) => void;
    const retry = retryPendingLogouts(() => new Promise((resolve) => { late = resolve; }));
    await jest.advanceTimersByTimeAsync(PUSH_TOKEN_READ_MS - 1);
    expect(mockLogoutSession).toHaveBeenCalledTimes(1);
    await jest.advanceTimersByTimeAsync(1);
    await retry;
    // Sent unread, as a token that could not be read at sign-out is; the late answer changes nothing.
    expect(mockLogoutSession).toHaveBeenLastCalledWith("access-b", "refresh-b", null);
    late("Expo[late]");
    await jest.advanceTimersByTimeAsync(0);
    expect(mockLogoutSession).toHaveBeenCalledTimes(2);
    expect(owed()).toEqual([]);
  } finally {
    jest.useRealTimers();
  }
});

it("answers a push token read that rejects as unread", async () => {
  const failure = new Error("no permission");
  await expect(pushTokenWithin(() => Promise.reject(failure))).resolves.toBeNull();
  expect(jest.requireMock<{ reportFailure: jest.Mock }>("@/lib/sentry").reportFailure).toHaveBeenCalledWith("sign_out", failure);
  await expect(pushTokenWithin(async () => "Expo[phone]")).resolves.toBe("Expo[phone]");
});

it("makes a deferred logout durable after a write failure while still offline", async () => {
  mockLogoutSession.mockResolvedValue(false);
  await endServerSession(Promise.resolve(LOGOUT_A));
  const store = jest.requireMock<{ setItemAsync: jest.Mock }>("expo-secure-store");
  store.setItemAsync.mockRejectedValueOnce(new Error("locked"));
  await endServerSession(Promise.resolve(LOGOUT_B));
  expect(owed()).toEqual(["access-a"]);
  await retryPendingLogouts(async () => null);
  expect(owed()).toEqual(["access-a", "access-b"]);
  mockLogoutSession.mockResolvedValue(true);
  await retryPendingLogouts(async () => null);
  expect(owed()).toEqual([]);
});

it("keeps recovery active until removing a settled logout succeeds", async () => {
  jest.useFakeTimers();
  mockStore.set(KEY, JSON.stringify([{ ...LOGOUT_A, queuedAt: Date.now() }]));
  const store = jest.requireMock<{ deleteItemAsync: jest.Mock }>("expo-secure-store");
  store.deleteItemAsync.mockRejectedValueOnce(new Error("store locked"));
  mockLogoutSession.mockResolvedValue(true);
  const stop = watchPendingLogouts(async () => null);
  try {
    await jest.advanceTimersByTimeAsync(0);
    expect(mockStore.has(KEY)).toBe(true);
    await jest.advanceTimersByTimeAsync(5_001);
    expect(mockStore.has(KEY)).toBe(false);
  } finally {
    stop();
    jest.useRealTimers();
  }
});
