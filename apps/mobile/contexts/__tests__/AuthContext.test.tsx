import React, { useLayoutEffect } from "react";
import { Text } from "react-native";
import { act, fireEvent, render } from "@testing-library/react-native";

import { AuthProvider, readDevicePushToken, useAuth, useAuthUserReader } from "@/contexts/AuthContext";
import { api, loginWithDev, loginWithEmail, setTokenRefreshHandler, type User } from "@/lib/api";
import { logoutSession } from "@/lib/api/logout";
import { clearOnboarded, clearToken, CorruptSessionError, getOnboarded, getToken, setTokenPair } from "@/lib/auth/session";
import { cachedUserMatchesToken, clearCachedUser, readCachedUser, writeCachedUser } from "@/lib/auth/cachedUser";
import { ensureLocale } from "@/lib/i18n";
import { reportCorruptSessionCleared } from "@/lib/sentry";
import { clearSignedOutAccount } from "@/lib/auth/signOutCleanup";
import { forgetSyncRecords } from "@/lib/storage/syncRecords";
import { clearImageCaches } from "@/lib/images/imageCaches";
import { onAppEvent } from "@/lib/appEvents";
import { confirmDialog } from "@/ui/overlay/dialogs";

jest.mock("@/lib/api", () => ({
  api: { me: jest.fn(), updateMe: jest.fn() },
  loginWithGoogle: jest.fn(), loginWithApple: jest.fn(), loginWithDev: jest.fn(), loginWithEmail: jest.fn(),
  setTokenRefreshHandler: jest.fn(), setUnauthorizedHandler: jest.fn(),
  setConsentRequiredHandler: jest.fn(),
}));
jest.mock("@/lib/auth/session", () => {
  let generation = 0;
  return {
    getSessionGeneration: () => generation,
    invalidateSession: () => ++generation,
    getToken: jest.fn(), getRefreshToken: jest.fn(async () => "refresh-a"),
    setTokenPair: jest.fn(async () => true),
    clearToken: jest.fn(async () => { generation++; }),
    getOnboarded: jest.fn(async () => true), setOnboarded: jest.fn(), clearOnboarded: jest.fn(),
    CorruptSessionError: class CorruptSessionError extends Error {},
  };
});
jest.mock("@/lib/auth/cachedUser", () => ({
  cachedUserMatchesToken: jest.fn(() => true),
  readCachedUser: jest.fn(), writeCachedUser: jest.fn(), clearCachedUser: jest.fn(),
  mergeCachedUser: (value: User) => value,
}));
jest.mock("@/lib/theme/colors", () => ({ useTheme: () => ({ bg: "white", primary: "blue" }) }));
jest.mock("@/lib/i18n", () => ({ ensureLocale: jest.fn() }));
// The phone's language, which a launch with no account of its own is drawn in.
jest.mock("@/lib/i18n/deviceLanguage", () => ({ deviceLanguage: () => "pt" }));
jest.mock("@/contexts/useBootstrapSync", () => ({ useBootstrapSync: jest.fn() }));
jest.mock("@/lib/api/logout", () => ({ logoutSession: jest.fn() }));
jest.mock("@/lib/auth/apple", () => ({ signInWithAppleCredentials: jest.fn() }));
jest.mock("@/lib/auth/google", () => ({ signInWithGoogleIdToken: jest.fn(), signOutGoogle: jest.fn() }));
jest.mock("@/lib/auth/signOutCleanup", () => ({ clearSignedOutAccount: jest.fn() }));
jest.mock("@/lib/sentry", () => ({ reportCorruptSessionCleared: jest.fn(), reportFailure: jest.fn() }));
jest.mock("@/lib/storage/syncRecords", () => ({ forgetSyncRecords: jest.fn(async () => undefined) }));
jest.mock("@/lib/images/imageCaches", () => ({ clearImageCaches: jest.fn(async () => undefined) }));
jest.mock("@/features/notifications/model/pushNotifications", () => ({ devicePushToken: jest.fn(async () => null) }));
// The owed-logout queue is lib/auth/pendingLogout.test.ts's: here it hands the logout straight on.
jest.mock("@/lib/auth/pendingLogout", () => ({
  endServerSession: async (logout: Promise<{ accessToken: string; refreshToken: string | null; pushToken: string | null }>) => {
    const { logoutSession: send } = jest.requireMock("@/lib/api/logout");
    const entry = await logout;
    await send(entry.accessToken, entry.refreshToken, entry.pushToken);
  },
}));
jest.mock("@/ui/overlay/dialogs", () => ({ confirmDialog: jest.fn(async () => true) }));

const userA = { id: "account-a", name: "Alice", locale: "en" } as User;
const userB = { id: "account-b", name: "Bob", locale: "en" } as User;
let current: ReturnType<typeof useAuth>;
/** Each `onboarded` the app below the shell was drawn with, in order. */
let drawnOnboarded: boolean[] = [];

function Probe() {
  const auth = useAuth();
  useLayoutEffect(() => { current = auth; drawnOnboarded.push(auth.onboarded); }, [auth]);
  return <Text>{auth.user?.name ?? "signed-out"}</Text>;
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}

async function settle() {
  for (let i = 0; i < 10; i += 1) await Promise.resolve();
}

async function mount() {
  return render(<AuthProvider><Probe /></AuthProvider>);
}

beforeEach(() => {
  jest.clearAllMocks();
  (getToken as jest.Mock).mockResolvedValue("access-a");
  (readCachedUser as jest.Mock).mockResolvedValue(userA);
  (api.me as jest.Mock).mockResolvedValue(userA);
  (logoutSession as jest.Mock).mockResolvedValue({ done: true, retryAfterMs: null });
  (loginWithDev as jest.Mock).mockResolvedValue({ access_token: "access-b", refresh_token: "refresh-b", user: userB });
});

it("signs in to the store-review account with the email and password given, and saves its pair", async () => {
  (loginWithEmail as jest.Mock).mockResolvedValue({ access_token: "access-r", refresh_token: "refresh-r", user: userB });
  await mount();
  await act(async () => { await current.signOut(); await current.signInWithEmail("review@getraylem.com", { password: "pass word" }); });
  expect(loginWithEmail).toHaveBeenCalledWith("review@getraylem.com", { password: "pass word" });
  expect(setTokenPair).toHaveBeenCalledWith("access-r", "refresh-r", expect.any(Number));
  expect(current.token).toBe("access-r");
  expect(current.user?.id).toBe(userB.id);
});

it("reads the current user for a row's handler without re-rendering the row on a profile patch", async () => {
  const rowRendered = jest.fn<void, [() => User | null]>();
  function Row() {
    rowRendered(useAuthUserReader());
    return null;
  }
  const row = <Row />;
  await render(<AuthProvider><Probe />{row}</AuthProvider>);
  const settled = rowRendered.mock.calls.length;
  const reader = rowRendered.mock.calls.at(-1)![0];

  await act(async () => { current.mergeUser({ name: "Alice B." }); });
  expect(current.user?.name).toBe("Alice B.");
  expect(rowRendered).toHaveBeenCalledTimes(settled);
  expect(reader()?.name).toBe("Alice B.");
});

it("asks for consent again when the server refuses a turn for want of it", async () => {
  (api.me as jest.Mock).mockResolvedValue({ ...userA, ai_data_consent_at: "2026-10-19T09:00:00Z" });
  await mount();
  const { setConsentRequiredHandler } = jest.requireMock("@/lib/api");
  await act(async () => { setConsentRequiredHandler.mock.calls.at(-1)[0](); });
  expect(current.user?.ai_data_consent_at).toBeNull();
  expect(current.user?.id).toBe(userA.id);
});

it("clears the visible account before a slow logout request finishes", async () => {
  const logout = deferred<void>();
  (logoutSession as jest.Mock).mockReturnValue(logout.promise);
  await mount();
  let pending!: Promise<void>;
  await act(async () => { pending = current.signOut(); });
  expect(current.user).toBeNull();
  expect(current.token).toBeNull();
  await act(async () => { logout.resolve(); await pending; });
});

it("does not restore an account or its cache when startup validation finishes after signout", async () => {
  const me = deferred<User>();
  (api.me as jest.Mock).mockReturnValue(me.promise);
  await mount();
  await act(async () => { await current.signOut(); });
  (writeCachedUser as jest.Mock).mockClear();
  await act(async () => { me.resolve(userA); });
  expect(current.user).toBeNull();
  expect(writeCachedUser).not.toHaveBeenCalled();
});

it("keeps one startup read while a local profile merge rerenders the provider", async () => {
  const me = deferred<User>();
  (api.me as jest.Mock).mockReturnValue(me.promise);
  await mount();
  expect(current.user?.name).toBe("Alice");
  await act(async () => { current.mergeUser({ name: "Alice edited" }); });
  expect(api.me).toHaveBeenCalledTimes(1);
  await act(async () => { me.resolve(userA); });
  expect(current.user?.name).toBe("Alice edited");
  expect(api.me).toHaveBeenCalledTimes(1);
});

it("keeps the refreshed access token when uncached startup validation succeeds", async () => {
  (readCachedUser as jest.Mock).mockResolvedValue(null);
  (api.me as jest.Mock).mockImplementation(async () => {
    (getToken as jest.Mock).mockResolvedValue("access-refreshed");
    const callback = (setTokenRefreshHandler as jest.Mock).mock.calls.at(-1)[0];
    callback("access-refreshed", userA);
    return userA;
  });
  await mount();
  expect(current.user?.id).toBe(userA.id);
  expect(current.token).toBe("access-refreshed");
});

it("ignores a profile refresh belonging to a previous account", async () => {
  await mount();
  const me = deferred<User>();
  (api.me as jest.Mock).mockReturnValue(me.promise);
  let pending!: Promise<User | null>;
  await act(async () => { pending = current.refreshUser(); });
  await act(async () => { await current.signOut(); await current.signInWithDev(); });
  (writeCachedUser as jest.Mock).mockClear();
  let read: User | null | undefined;
  await act(async () => { me.resolve(userA); read = await pending; });
  // The caller is told nothing of the account it no longer serves.
  expect(read).toBeNull();
  expect(current.user?.id).toBe(userB.id);
  expect(writeCachedUser).not.toHaveBeenCalled();
});

it("does not roll back a new account when the previous account's profile update fails", async () => {
  await mount();
  const update = deferred<User>();
  (api.updateMe as jest.Mock).mockReturnValue(update.promise);
  let pending!: Promise<void>;
  await act(async () => { pending = current.updateUser({ name: "Changed" }).catch(() => {}); });
  await act(async () => { await current.signOut(); await current.signInWithDev(); });
  await act(async () => { update.reject(new Error("offline")); await pending; });
  expect(current.user?.id).toBe(userB.id);
});

it("rejects a failed profile save even when a newer save owns the user by then", async () => {
  // It resolved, so a place it carried counted as saved though the server never got it
  // (review, 2026-11-09).
  await mount();
  const first = deferred<User>();
  (api.updateMe as jest.Mock).mockReturnValueOnce(first.promise).mockResolvedValueOnce(userA);
  let older!: Promise<void>;
  let newer!: Promise<void>;
  await act(async () => { older = current.updateUser({ location: "Oakland, CA" }); });
  await act(async () => { newer = current.updateUser({ name: "Edited" }); });
  const outcome = older.then(() => "saved", () => "failed");
  await act(async () => { first.reject(new Error("offline")); await newer; });
  await expect(outcome).resolves.toBe("failed");
});

it("shows each save at once and sends them one at a time, in the order they were made", async () => {
  // The owner's report (2026-11-11): quick taps on two switches did not all land.
  await mount();
  const first = deferred<User>();
  (api.updateMe as jest.Mock)
    .mockReturnValueOnce(first.promise)
    .mockResolvedValueOnce({ ...userA, memory_enabled: false, web_search_enabled: false });
  let saves!: Promise<void[]>;
  await act(async () => {
    saves = Promise.all([
      current.updateUser({ memory_enabled: false }),
      current.updateUser({ web_search_enabled: false }),
    ]);
  });
  // Both shown already; the second waits for the first's answer before it is sent.
  expect(current.user?.memory_enabled).toBe(false);
  expect(current.user?.web_search_enabled).toBe(false);
  expect((api.updateMe as jest.Mock).mock.calls.map(([, patch]) => patch)).toEqual([{ memory_enabled: false }]);
  await act(async () => {
    first.resolve({ ...userA, memory_enabled: false });
    await saves;
  });
  expect((api.updateMe as jest.Mock).mock.calls.map(([, patch]) => patch)).toEqual([
    { memory_enabled: false },
    { web_search_enabled: false },
  ]);
  expect(current.user?.web_search_enabled).toBe(false);
});

it("keeps the latest sign-in when an older sign-in completes last", async () => {
  await mount();
  const older = deferred<{ access_token: string; refresh_token: string; user: User }>();
  (loginWithDev as jest.Mock).mockReturnValueOnce(older.promise);
  let pending!: Promise<void>;
  await act(async () => { pending = current.signInWithDev(); });
  await act(async () => { await current.signInWithDev(); });
  (setTokenPair as jest.Mock).mockClear();
  await act(async () => {
    older.resolve({ access_token: "access-old", refresh_token: "refresh-old", user: userA });
    await pending;
  });
  expect(current.user?.id).toBe(userB.id);
  expect(setTokenPair).not.toHaveBeenCalled();
});

it("does not persist credentials from a sign-in cancelled by signout", async () => {
  await mount();
  const login = deferred<{ access_token: string; refresh_token: string; user: User }>();
  (loginWithDev as jest.Mock).mockReturnValue(login.promise);
  let pending!: Promise<void>;
  await act(async () => { pending = current.signInWithDev(); });
  await act(async () => { await current.signOut(); });
  await act(async () => {
    login.resolve({ access_token: "access-b", refresh_token: "refresh-b", user: userB });
    await pending;
  });
  expect(current.user).toBeNull();
  expect(setTokenPair).not.toHaveBeenCalled();
});

it("does not let a retained merge callback change the next account", async () => {
  await mount();
  const mergePreviousUser = current.mergeUser;
  await act(async () => { await current.signOut(); await current.signInWithDev(); });
  await act(async () => { mergePreviousUser({ name: "Alice's delayed update" }); });
  expect(current.user?.name).toBe("Bob");
});

it("does not bootstrap account preferences from cached display defaults", async () => {
  const me = deferred<User>();
  (api.me as jest.Mock).mockReturnValue(me.promise);
  await mount();
  const { useBootstrapSync } = jest.requireMock("@/contexts/useBootstrapSync");
  expect(current.user?.id).toBe(userA.id);
  expect(useBootstrapSync.mock.calls.at(-1)[0]).toEqual(expect.objectContaining({ token: null, user: null }));
  await act(async () => { me.resolve(userA); });
  expect(useBootstrapSync.mock.calls.at(-1)[0]).toEqual(expect.objectContaining({ token: "access-a", user: userA }));
});

it("retries secure credential loading without treating a storage failure as logout", async () => {
  (getToken as jest.Mock).mockRejectedValueOnce(new Error("keychain unavailable"));
  const rendered = await mount();
  expect(rendered.getByText("login.error_generic")).toBeTruthy();
  expect(rendered.queryByText("signed-out")).toBeNull();
  await fireEvent.press(rendered.getByRole("button", { name: "common.retry" }));
  expect(current.user?.id).toBe(userA.id);
});

it("retries offline startup without a cached user", async () => {
  (readCachedUser as jest.Mock).mockResolvedValue(null);
  (api.me as jest.Mock).mockRejectedValueOnce(new Error("offline"));
  const rendered = await mount();
  expect(rendered.getByText("login.error_generic")).toBeTruthy();
  expect(rendered.queryByText("signed-out")).toBeNull();
  await fireEvent.press(rendered.getByRole("button", { name: "common.retry" }));
  expect(current.user?.id).toBe(userA.id);
});

it("signs out when startup validation reports a genuine unauthorized session", async () => {
  (readCachedUser as jest.Mock).mockResolvedValue(null);
  (api.me as jest.Mock).mockImplementation(async () => {
    const { setUnauthorizedHandler } = jest.requireMock("@/lib/api");
    setUnauthorizedHandler.mock.calls.at(-1)[0]();
    throw new Error("unauthorized");
  });
  const rendered = await mount();
  expect(rendered.getByText("signed-out")).toBeTruthy();
  expect(rendered.queryByText("login.error_generic")).toBeNull();
});

// The server ended the session (it expired, or another device signed it out): the user did not
// sign out, so they come back to sign-in, not the introduction (and its Pro offer), and the same
// account finds its unsent drafts (the drafts file names the account; only it reads it back).
it("sends a session the server ended to sign-in, keeping the introduction done and the drafts", async () => {
  await mount();
  const { setUnauthorizedHandler } = jest.requireMock("@/lib/api");
  await act(async () => { setUnauthorizedHandler.mock.calls.at(-1)[0](); });
  expect(current.token).toBeNull();
  expect(current.onboarded).toBe(true);
  expect(clearOnboarded).not.toHaveBeenCalled();
  expect(clearSignedOutAccount).toHaveBeenCalledWith(userA.id, { keepDrafts: true });
});

// A launch with no cached profile is refused before any profile is read: the account is only the
// stored token's, and its drafts are kept under its id.
it("names the stored token's account when a launch with no profile is refused", async () => {
  const token = `h.${btoa(JSON.stringify({ sub: userA.id, exp: Math.floor(Date.now() / 1000) + 600 }))}.s`;
  (getToken as jest.Mock).mockResolvedValue(token);
  (readCachedUser as jest.Mock).mockResolvedValue(null);
  (api.me as jest.Mock).mockImplementation(async () => {
    const { setUnauthorizedHandler } = jest.requireMock("@/lib/api");
    setUnauthorizedHandler.mock.calls.at(-1)[0]();
    throw new Error("unauthorized");
  });
  await mount();
  expect(current.onboarded).toBe(true);
  expect(clearSignedOutAccount).toHaveBeenCalledWith(userA.id, { keepDrafts: true });
});

it("clears the drafts and the introduction on a sign-out the user chose", async () => {
  await mount();
  await act(async () => { await current.signOut(); });
  expect(current.onboarded).toBe(false);
  expect(clearOnboarded).toHaveBeenCalled();
  expect(clearSignedOutAccount).toHaveBeenCalledWith(userA.id, { keepDrafts: false });
});

it("does not authenticate credentials returned by a dismissed native login", async () => {
  const native = deferred<string>();
  const { signInWithGoogleIdToken } = jest.requireMock("@/lib/auth/google");
  const { loginWithGoogle } = jest.requireMock("@/lib/api");
  signInWithGoogleIdToken.mockReturnValue(native.promise);
  await mount();
  let pending!: Promise<void>;
  await act(async () => { pending = current.signInWithGoogle(); });
  await act(async () => { await current.signOut(); });
  await act(async () => { native.resolve("id-token"); await pending; });
  expect(loginWithGoogle).not.toHaveBeenCalled();
});

it("waits for local account cleanup before another login, without waiting for backend logout", async () => {
  const cleanup = deferred<void>();
  const logout = deferred<void>();
  const { clearSignedOutAccount } = jest.requireMock("@/lib/auth/signOutCleanup");
  clearSignedOutAccount.mockReturnValueOnce(cleanup.promise);
  (logoutSession as jest.Mock).mockReturnValueOnce(logout.promise);
  await mount();
  let signingOut!: Promise<void>;
  let signingIn!: Promise<void>;
  await act(async () => {
    signingOut = current.signOut();
    signingIn = current.signInWithDev();
  });
  expect(current.user).toBeNull();
  expect(loginWithDev).not.toHaveBeenCalled();
  await act(async () => { cleanup.resolve(); await signingOut; await signingIn; });
  expect(current.user?.id).toBe(userB.id);
  await act(async () => { logout.resolve(); });
  expect(current.user?.id).toBe(userB.id);
});

it("never paints another account's cached profile while validating stored credentials", async () => {
  const me = deferred<User>();
  const { cachedUserMatchesToken } = jest.requireMock("@/lib/auth/cachedUser");
  cachedUserMatchesToken.mockReturnValueOnce(false);
  (api.me as jest.Mock).mockReturnValue(me.promise);
  const rendered = await mount();
  expect(rendered.queryByText("Alice")).toBeNull();
  await act(async () => { me.resolve(userB); });
  expect(current.user?.id).toBe(userB.id);
});

it("preserves matching cached first paint during a temporary startup outage", async () => {
  (api.me as jest.Mock).mockRejectedValue(new Error("offline"));
  const rendered = await mount();
  expect(rendered.getByText("Alice")).toBeTruthy();
  expect(current.token).toBe("access-a");
  expect(rendered.queryByText("login.error_generic")).toBeNull();
});

it("keeps bootstrap gated when a profile edit supersedes startup validation and then fails", async () => {
  const me = deferred<User>();
  const update = deferred<User>();
  const cached = { ...userA, push_notifications_enabled: false, reminder_lead_minutes: 0 };
  const verified = { ...userA, push_notifications_enabled: true, reminder_lead_minutes: 30 };
  (readCachedUser as jest.Mock).mockResolvedValue(cached);
  (api.me as jest.Mock).mockReturnValueOnce(me.promise);
  (api.updateMe as jest.Mock).mockReturnValueOnce(update.promise);
  await mount();
  const { useBootstrapSync } = jest.requireMock("@/contexts/useBootstrapSync");
  let pending!: Promise<void>;
  await act(async () => { pending = current.updateUser({ name: "Edited" }).catch(() => {}); });
  await act(async () => { me.resolve(verified); });
  expect(useBootstrapSync.mock.calls.at(-1)[0]).toEqual(expect.objectContaining({ token: null, user: null }));
  await act(async () => { update.reject(new Error("offline")); await pending; });
  expect(current.user).toEqual(cached);
  expect(useBootstrapSync.mock.calls.at(-1)[0]).toEqual(expect.objectContaining({ token: null, user: null }));

  (api.me as jest.Mock).mockResolvedValueOnce(verified);
  await act(async () => { await current.refreshUser(); });
  expect(useBootstrapSync.mock.calls.at(-1)[0]).toEqual(expect.objectContaining({ token: "access-a", user: verified }));
});

it("enables bootstrap when a superseding profile edit adopts a full server profile", async () => {
  const me = deferred<User>();
  const update = deferred<User>();
  const verified = { ...userA, name: "Edited", push_notifications_enabled: true, reminder_lead_minutes: 30 };
  (api.me as jest.Mock).mockReturnValueOnce(me.promise);
  (api.updateMe as jest.Mock).mockReturnValueOnce(update.promise);
  await mount();
  const { useBootstrapSync } = jest.requireMock("@/contexts/useBootstrapSync");
  let pending!: Promise<void>;
  await act(async () => { pending = current.updateUser({ name: "Edited" }); });
  await act(async () => { me.resolve(userA); });
  expect(useBootstrapSync.mock.calls.at(-1)[0]).toEqual(expect.objectContaining({ token: null, user: null }));
  await act(async () => { update.resolve(verified); await pending; });
  expect(useBootstrapSync.mock.calls.at(-1)[0]).toEqual(expect.objectContaining({ token: "access-a", user: verified }));
});

it("restores an unvalidated cache flag when a failed edit rolls back after token refresh", async () => {
  const me = deferred<User>();
  const update = deferred<User>();
  const verified = { ...userA, push_notifications_enabled: true, reminder_lead_minutes: 30 };
  (api.me as jest.Mock).mockReturnValueOnce(me.promise);
  (api.updateMe as jest.Mock).mockReturnValueOnce(update.promise);
  await mount();
  const { useBootstrapSync } = jest.requireMock("@/contexts/useBootstrapSync");
  let pending!: Promise<void>;
  await act(async () => { pending = current.updateUser({ name: "Edited" }).catch(() => {}); });
  await act(async () => {
    const refresh = (setTokenRefreshHandler as jest.Mock).mock.calls.at(-1)[0];
    refresh("refreshed", verified);
  });
  // Read before the waiting save, the refresh's profile neither shows nor validates.
  expect(useBootstrapSync.mock.calls.at(-1)[0]).toEqual(expect.objectContaining({ token: null, user: null }));
  expect(current.user?.name).toBe("Edited");
  await act(async () => { update.reject(new Error("offline")); await pending; me.resolve(verified); });
  expect(current.user).toEqual(userA);
  expect(useBootstrapSync.mock.calls.at(-1)[0]).toEqual(expect.objectContaining({ token: null, user: null }));
});

// The refresh read the profile before a save still waiting: merged, it put the edited name back
// until the save answered (auth review, 2026-12-21). The save's answer is the newer read.
it("keeps an edit shown while its save waits, through a token refresh with the older profile", async () => {
  const update = deferred<User>();
  (api.updateMe as jest.Mock).mockReturnValueOnce(update.promise);
  await mount();
  let pending!: Promise<void>;
  await act(async () => { pending = current.updateUser({ name: "Edited" }); });
  await act(async () => {
    const refresh = (setTokenRefreshHandler as jest.Mock).mock.calls.at(-1)[0];
    refresh("refreshed", { ...userA, name: "Alice" });
  });
  expect(current.token).toBe("refreshed");
  expect(current.user?.name).toBe("Edited");
  await act(async () => { update.resolve({ ...userA, name: "Edited" }); await pending; });
  expect(current.user?.name).toBe("Edited");
});

// A change landed while a refresh was out (a setting accepted in chat, consent given): the
// refresh's profile is older, and merging it reverted the change (review of #3197).
// After a purchase the subscription sync's read refreshes the token first; the refresh's profile,
// read before the sync, lands, then the sync's answer must still land over it.
it("lets a read that lands after a token refresh's profile replace it", async () => {
  await mount();
  const sync = deferred<User>();
  let pending!: Promise<User | null>;
  await act(async () => { pending = current.refreshUser(() => sync.promise); });
  const [refresh, began] = (setTokenRefreshHandler as jest.Mock).mock.calls.at(-1);
  await act(async () => { refresh("rotated", { ...userA, plan: "free" }, began()); });
  await act(async () => {
    sync.resolve({ ...userA, plan: "pro" } as User);
    await pending;
  });
  expect(current.user?.plan).toBe("pro");
});

it("keeps a subscription sync that landed while a token refresh was outstanding", async () => {
  await mount();
  const sync = deferred<User>();
  let pending!: Promise<User | null>;
  await act(async () => { pending = current.refreshUser(() => sync.promise); });
  const [refresh, began] = (setTokenRefreshHandler as jest.Mock).mock.calls.at(-1);
  const snapshot = began();
  await act(async () => {
    sync.resolve({ ...userA, plan: "pro" } as User);
    await pending;
  });
  await act(async () => { refresh("rotated", { ...userA, plan: "free" }, snapshot); });
  expect(current.token).toBe("rotated");
  expect(current.user?.plan).toBe("pro");
});

it("keeps a change made while a token refresh was out over the refresh's older profile", async () => {
  await mount();
  const [refresh, began] = (setTokenRefreshHandler as jest.Mock).mock.calls.at(-1);
  const snapshot = began();
  await act(async () => { current.mergeUser({ name: "Changed" }); });
  await act(async () => { refresh("refreshed", { ...userA, name: "Alice" }, snapshot); });
  expect(current.token).toBe("refreshed");
  expect(current.user?.name).toBe("Changed");
  // A refresh begun after the change brings the newest profile.
  await act(async () => { refresh("refreshed-2", { ...userA, name: "Alice" }, began()); });
  expect(current.user?.name).toBe("Alice");
});

// A refresh begun while a save was out may have read the profile before the save committed:
// merged after the save answered, it reverted the edit (review of #3197).
it("keeps a saved edit over a token refresh begun while its save was out", async () => {
  const update = deferred<User>();
  (api.updateMe as jest.Mock).mockReturnValueOnce(update.promise);
  await mount();
  const [refresh, began] = (setTokenRefreshHandler as jest.Mock).mock.calls.at(-1);
  let pending!: Promise<void>;
  await act(async () => { pending = current.updateUser({ name: "Edited" }); });
  const snapshot = began();
  await act(async () => { update.resolve({ ...userA, name: "Edited" }); await pending; });
  await act(async () => { refresh("refreshed", { ...userA, name: "Alice" }, snapshot); });
  expect(current.token).toBe("refreshed");
  expect(current.user?.name).toBe("Edited");
});

describe("launch restore", () => {
  it("does not wait on the profile file when signed out", async () => {
    (getToken as jest.Mock).mockResolvedValueOnce(null);
    (readCachedUser as jest.Mock).mockReturnValue(new Promise(() => {}));
    const screen = await mount();
    expect(screen.getByText("signed-out")).toBeTruthy();
    expect(readCachedUser).not.toHaveBeenCalled();
  });

  it("offers Retry alone until the slow credential read can identify the session to revoke", async () => {
    jest.useFakeTimers();
    try {
      const stored = deferred<string>();
      (getToken as jest.Mock).mockReturnValueOnce(stored.promise);
      (readCachedUser as jest.Mock).mockResolvedValue(null);
      (api.me as jest.Mock).mockReturnValueOnce(deferred<User>().promise);
      const screen = await mount();
      await act(async () => jest.advanceTimersByTime(4000));
      expect(screen.getByRole("button", { name: "common.retry" })).toBeTruthy();
      expect(screen.queryByRole("button", { name: "settings.sign_out" })).toBeNull();
      await act(async () => stored.resolve("access-a"));
      await fireEvent.press(screen.getByRole("button", { name: "settings.sign_out" }));
      await act(settle);
      expect(logoutSession).toHaveBeenCalledWith("access-a", "refresh-a", null);
    } finally {
      jest.useRealTimers();
    }
  });

  // Review of #3163: the restore landing under the dialog unmounted the shell, and the confirmed
  // Sign out was dropped.
  it("signs out once confirmed even when the restore lands while the dialog is open", async () => {
    jest.useFakeTimers();
    try {
      const me = deferred<User>();
      const answer = deferred<boolean>();
      (readCachedUser as jest.Mock).mockResolvedValue(null);
      (api.me as jest.Mock).mockReturnValueOnce(me.promise);
      (confirmDialog as jest.Mock).mockReturnValueOnce(answer.promise);
      const screen = await mount();
      await act(async () => jest.advanceTimersByTime(4000));
      await fireEvent.press(screen.getByRole("button", { name: "settings.sign_out" }));
      await act(async () => { me.resolve(userA); });
      expect(current.user?.id).toBe(userA.id);
      await act(async () => { answer.resolve(true); await settle(); });
      expect(clearToken).toHaveBeenCalledTimes(1);
      expect(current.user).toBeNull();
      expect(logoutSession).toHaveBeenCalled();
    } finally {
      jest.useRealTimers();
    }
  });

  // Review of #3163: Sign out on a signed-out launch cleared onboarding, so the introduction showed again.
  it("offers Retry alone while a signed-out launch reads onboarding slowly", async () => {
    jest.useFakeTimers();
    try {
      (getToken as jest.Mock).mockResolvedValueOnce(null);
      (getOnboarded as jest.Mock).mockReturnValueOnce(deferred<boolean>().promise);
      const screen = await mount();
      await act(async () => jest.advanceTimersByTime(4000));
      expect(screen.getByRole("button", { name: "common.retry" })).toBeTruthy();
      expect(screen.queryByRole("button", { name: "settings.sign_out" })).toBeNull();
    } finally {
      jest.useRealTimers();
    }
  });

  // Review of #3163: a corrupt record has no session to end; its own branch clears it.
  it("offers Retry alone while a corrupt record's launch reads slowly", async () => {
    jest.useFakeTimers();
    try {
      (getToken as jest.Mock).mockRejectedValueOnce(new CorruptSessionError());
      (getOnboarded as jest.Mock).mockReturnValueOnce(deferred<boolean>().promise);
      const screen = await mount();
      await act(async () => jest.advanceTimersByTime(4000));
      expect(screen.getByRole("button", { name: "common.retry" })).toBeTruthy();
      expect(screen.queryByRole("button", { name: "settings.sign_out" })).toBeNull();
    } finally {
      jest.useRealTimers();
    }
  });

  it("offers recovery during a slow validation and ignores the first answer after Retry", async () => {
    jest.useFakeTimers();
    try {
      const old = deferred<User>();
      (readCachedUser as jest.Mock).mockResolvedValue(null);
      const next = deferred<User>();
      (api.me as jest.Mock).mockReturnValueOnce(old.promise).mockReturnValueOnce(next.promise);
      const screen = await mount();
      await act(async () => jest.advanceTimersByTime(4000));
      expect(screen.getByText("login.slow_restore")).toBeTruthy();
      const retry = screen.getByRole("button", { name: "common.retry" });
      await act(async () => {
        const pressed = fireEvent.press(retry);
        old.resolve(userB);
        await pressed;
        await settle();
      });
      expect(screen.queryByText("login.slow_restore")).toBeNull();
      await act(async () => jest.advanceTimersByTime(4000));
      expect(screen.getByText("login.slow_restore")).toBeTruthy();
      await act(async () => { next.resolve(userA); await settle(); });
      // First read, Retry read, Retry validation. The obsolete validation must
      // already be fenced at the tap, before cleanup of the previous effect.
      expect(getToken).toHaveBeenCalledTimes(3);
      expect(current.user).toEqual(userA);
    } finally {
      jest.useRealTimers();
    }
  });

  it("reports the restore from the cache before /auth/me answers", async () => {
    const me = deferred<User>();
    (api.me as jest.Mock).mockReturnValue(me.promise);
    const onRestored = jest.fn();
    await render(<AuthProvider onRestored={onRestored}><Probe /></AuthProvider>);
    expect(onRestored).toHaveBeenCalled();
    expect(current.user?.id).toBe(userA.id);
    expect(current.profileValidated).toBe(false);

    await act(async () => { me.resolve(userA); });
    expect(current.profileValidated).toBe(true);
  });

  it("reports a signed-out launch, and one whose restore failed, so the splash can go", async () => {
    (getToken as jest.Mock).mockResolvedValueOnce(null);
    const signedOut = jest.fn();
    const first = await render(<AuthProvider onRestored={signedOut}><Probe /></AuthProvider>);
    expect(signedOut).toHaveBeenCalled();
    await first.unmount();

    (readCachedUser as jest.Mock).mockResolvedValue(null);
    (api.me as jest.Mock).mockRejectedValue(new Error("offline"));
    const failed = jest.fn();
    await render(<AuthProvider onRestored={failed}><Probe /></AuthProvider>);
    expect(failed).toHaveBeenCalled();
  });

  it("waits for /auth/me without a cached account", async () => {
    const me = deferred<User>();
    (readCachedUser as jest.Mock).mockResolvedValue(null);
    (api.me as jest.Mock).mockReturnValue(me.promise);
    const onRestored = jest.fn();
    await render(<AuthProvider onRestored={onRestored}><Probe /></AuthProvider>);
    expect(onRestored).not.toHaveBeenCalled();
    await act(async () => { me.resolve(userA); });
    expect(onRestored).toHaveBeenCalled();
  });
});

describe("a cache that is not this sign-in's", () => {
  // Its language goes with it, back to the phone's ("pt" here), never to English.
  it("is cleared, and its language with it, when nobody is signed in", async () => {
    (getToken as jest.Mock).mockResolvedValueOnce(null);
    (readCachedUser as jest.Mock).mockResolvedValue({ ...userA, locale: "es" });
    await mount();
    expect(clearCachedUser).toHaveBeenCalled();
    expect(ensureLocale).toHaveBeenCalledWith("pt");
    expect(ensureLocale).not.toHaveBeenCalledWith("en");
    expect(current.user).toBeNull();
  });

  it("is cleared when it belongs to another account than the stored token", async () => {
    (cachedUserMatchesToken as jest.Mock).mockReturnValueOnce(false);
    (readCachedUser as jest.Mock).mockResolvedValue({ ...userB, locale: "es" });
    await mount();
    expect(clearCachedUser).toHaveBeenCalled();
    expect(ensureLocale).toHaveBeenCalledWith("pt");
    expect(current.user?.id).toBe(userA.id);
  });

  it("is kept for the signed-in account", async () => {
    const french = { ...userA, locale: "fr" };
    (readCachedUser as jest.Mock).mockResolvedValue(french);
    (api.me as jest.Mock).mockResolvedValue(french);
    await mount();
    expect(clearCachedUser).not.toHaveBeenCalled();
    expect(ensureLocale).not.toHaveBeenCalledWith("pt");
  });
});

it("forgets the push and location sync records when an account signs in", async () => {
  (getToken as jest.Mock).mockResolvedValueOnce(null);
  await mount();
  await act(async () => { await current.signInWithDev(); });
  expect(forgetSyncRecords).toHaveBeenCalledTimes(1);
  expect(current.user?.id).toBe(userB.id);
});

it("clears the last account's pictures before another signs in, should its sign-out not have", async () => {
  (getToken as jest.Mock).mockResolvedValueOnce(null);
  const cleared = deferred<void>();
  (clearImageCaches as jest.Mock).mockReturnValueOnce(cleared.promise);
  await mount();
  let signingIn!: Promise<void>;
  await act(async () => { signingIn = current.signInWithDev(); });
  // The new account's token is saved only once the pictures are gone.
  expect(clearImageCaches).toHaveBeenCalledTimes(1);
  expect(setTokenPair).not.toHaveBeenCalled();
  await act(async () => { cleared.resolve(); await signingIn; });
  expect(setTokenPair).toHaveBeenCalledWith("access-b", "refresh-b", expect.any(Number));
  expect(current.user?.id).toBe(userB.id);
});

it("hands the server this device's push token with the logout", async () => {
  const { devicePushToken } = jest.requireMock("@/features/notifications/model/pushNotifications");
  devicePushToken.mockResolvedValueOnce("ExponentPushToken[this-phone]");
  await mount();
  await act(async () => { await current.signOut(); });
  await act(async () => { for (let i = 0; i < 10; i += 1) await Promise.resolve(); });
  expect(logoutSession).toHaveBeenCalledWith("access-a", "refresh-a", "ExponentPushToken[this-phone]");
});

it("reads this device's push token on demand for an owed logout (the root layout watches)", async () => {
  const { devicePushToken } = jest.requireMock("@/features/notifications/model/pushNotifications");
  devicePushToken.mockResolvedValueOnce("ExponentPushToken[this-phone]");
  await expect(readDevicePushToken()).resolves.toBe("ExponentPushToken[this-phone]");
  devicePushToken.mockRejectedValueOnce(new Error("expo push service down"));
  await expect(readDevicePushToken()).resolves.toBeNull();
});

it("still logs out when the push token cannot be read", async () => {
  const { devicePushToken } = jest.requireMock("@/features/notifications/model/pushNotifications");
  devicePushToken.mockRejectedValueOnce(new Error("expo push service down"));
  await mount();
  await act(async () => { await current.signOut(); });
  await act(async () => { for (let i = 0; i < 10; i += 1) await Promise.resolve(); });
  expect(logoutSession).toHaveBeenCalledWith("access-a", "refresh-a", null);
});

it("shows the account a sync returns without asking /auth/me again (NET-19)", async () => {
  await mount();
  (api.me as jest.Mock).mockClear();
  const synced = { ...userA, plan: "pro" } as User;
  const read = jest.fn(async () => synced);
  let returned: User | null = null;
  await act(async () => { returned = await current.refreshUser(read); });
  expect(read).toHaveBeenCalledWith(current.token);
  // The caller learns the plan the server holds (the plans page closes on it).
  expect(returned).toEqual(synced);
  expect(api.me).not.toHaveBeenCalled();
  expect(current.user?.plan).toBe("pro");
});

// Review of #2837: an edit that lands while the read is out stays on screen, and the caller
// still learns the plan the server holds (the plans page closes on it).
it("keeps an edit made while the read is out, and still returns the server's account", async () => {
  await mount();
  const synced = { ...userA, plan: "pro" } as User;
  let answer!: (user: User) => void;
  const read = jest.fn(() => new Promise<User>((resolve) => { answer = resolve; }));
  let pending!: Promise<User | null>;
  await act(async () => { pending = current.refreshUser(read); });
  await act(async () => { current.mergeUser({ name: "Alice B." }); });
  let returned: User | null = null;
  await act(async () => {
    answer(synced);
    returned = await pending;
  });
  expect(returned).toEqual(synced);
  expect(current.user?.name).toBe("Alice B.");
});

it("announces a save a later save overtook, so quiet hours still move the reminders", async () => {
  // Review, 2026-11-11: quiet hours on, then another switch off before the first answer; only the
  // last save's fields were announced, and the to-dos kept their old alert times.
  (api.me as jest.Mock).mockResolvedValueOnce({ ...userA, quiet_hours_enabled: false, push_suggestions_enabled: true });
  (api.updateMe as jest.Mock)
    .mockResolvedValueOnce({ ...userA, quiet_hours_enabled: true, push_suggestions_enabled: true })
    .mockResolvedValueOnce({ ...userA, quiet_hours_enabled: true, push_suggestions_enabled: false });
  await mount();
  const announced = jest.fn();
  const stop = onAppEvent("userUpdated", announced);
  await act(async () => {
    await Promise.all([
      current.updateUser({ quiet_hours_enabled: true }),
      current.updateUser({ push_suggestions_enabled: false }),
    ]);
  });
  expect(announced).toHaveBeenCalledWith({ fields: ["quiet_hours_enabled"] });
  expect(announced).toHaveBeenCalledWith({ fields: ["push_suggestions_enabled"] });
  stop();
});

it("puts back what the server has when two waiting saves both fail", async () => {
  (api.me as jest.Mock).mockResolvedValueOnce({ ...userA, memory_enabled: true, web_search_enabled: true });
  (api.updateMe as jest.Mock).mockRejectedValueOnce(new Error("offline")).mockRejectedValueOnce(new Error("offline"));
  await mount();
  await act(async () => {
    await Promise.allSettled([
      current.updateUser({ memory_enabled: false }),
      current.updateUser({ web_search_enabled: false }),
    ]);
  });
  // Neither saved: both switches show what the server has, not the first failed change.
  expect(current.user?.memory_enabled).toBe(true);
  expect(current.user?.web_search_enabled).toBe(true);
});

it("announces the profile fields the server saved, after it saved them", async () => {
  const update = deferred<User>();
  const saved = { ...userA, reminder_lead_minutes: 30 } as User;
  (api.me as jest.Mock).mockResolvedValueOnce({ ...userA, reminder_lead_minutes: 10 });
  (api.updateMe as jest.Mock).mockReturnValueOnce(update.promise).mockRejectedValueOnce(new Error("offline"));
  await mount();
  const announced = jest.fn();
  const stop = onAppEvent("userUpdated", announced);
  let pending!: Promise<void>;
  await act(async () => { pending = current.updateUser({ reminder_lead_minutes: 30, name: userA.name }); });
  // Shown at once, announced only once saved: the to-do list must not read the old instants.
  expect(announced).not.toHaveBeenCalled();
  await act(async () => { update.resolve(saved); await pending; });
  expect(announced).toHaveBeenCalledWith({ fields: ["reminder_lead_minutes"] });
  announced.mockClear();
  await act(async () => { await current.updateUser({ quiet_hours_enabled: true }).catch(() => {}); });
  expect(announced).not.toHaveBeenCalled();
  stop();
});

describe("the stored sign-in at launch", () => {
  it("is cleared when the record is corrupt, and the app opens on sign-in", async () => {
    (getToken as jest.Mock).mockRejectedValue(new CorruptSessionError());
    const rendered = await mount();

    expect(rendered.getByText("signed-out")).toBeTruthy();
    expect(rendered.queryByText("login.error_generic")).toBeNull();
    expect(clearToken).toHaveBeenCalledTimes(1);
    expect(clearCachedUser).toHaveBeenCalled();
    // Only a sign-out the user chose deletes the drafts file: an unreadable sign-in keeps it, as
    // its owner may be another account whose session the server ended.
    expect(clearSignedOutAccount).toHaveBeenCalledWith(userA.id, { keepDrafts: true });
    expect(api.me).not.toHaveBeenCalled();
    // Sign-in itself, not the introduction before it.
    expect(current.onboarded).toBe(true);
    expect(clearOnboarded).not.toHaveBeenCalled();
    // Counted once, and told nothing: not the record, a token or whose it was.
    expect(reportCorruptSessionCleared).toHaveBeenCalledTimes(1);
    expect(reportCorruptSessionCleared).toHaveBeenCalledWith();
  });

  it("is kept through a network error, and Retry restores it", async () => {
    (readCachedUser as jest.Mock).mockResolvedValue(null);
    (api.me as jest.Mock).mockRejectedValueOnce(new TypeError("Network request failed"));
    const rendered = await mount();

    expect(rendered.getByText("login.error_generic")).toBeTruthy();
    expect(rendered.getByRole("button", { name: "settings.sign_out" })).toBeTruthy();
    expect(clearToken).not.toHaveBeenCalled();

    await fireEvent.press(rendered.getByRole("button", { name: "common.retry" }));
    expect(current.user?.id).toBe(userA.id);
    expect(api.me).toHaveBeenCalledTimes(2);
    expect(clearToken).not.toHaveBeenCalled();
    // A read error is not a corrupt record: nothing was cleared, nothing counted as one.
    expect(reportCorruptSessionCleared).not.toHaveBeenCalled();
  });

  it("is kept when the keychain cannot be read yet", async () => {
    (getToken as jest.Mock).mockRejectedValueOnce(new Error("User interaction is not allowed"));
    const rendered = await mount();

    expect(rendered.getByText("login.error_generic")).toBeTruthy();
    expect(rendered.getByRole("button", { name: "settings.sign_out" })).toBeTruthy();
    expect(clearToken).not.toHaveBeenCalled();
    expect(reportCorruptSessionCleared).not.toHaveBeenCalled();
  });

  // Review of #3163: signing out of a launch that read no session cleared the introduction too,
  // and the user saw it again for an account the phone never saw.
  it("keeps the introduction when signing out of a launch that read no session", async () => {
    (getToken as jest.Mock).mockRejectedValueOnce(new Error("User interaction is not allowed"));
    const rendered = await mount();
    drawnOnboarded = [];
    await fireEvent.press(rendered.getByRole("button", { name: "settings.sign_out" }));
    await act(settle);
    expect(clearToken).toHaveBeenCalled();
    expect(clearOnboarded).not.toHaveBeenCalled();
    // Read before Sign out shows: leaving opens sign-in at once, never the introduction on the
    // way to it (review of #3163).
    expect(drawnOnboarded.length).toBeGreaterThan(0);
    expect(drawnOnboarded).not.toContain(false);
  });

  it("can be signed out of after a network error, the way Settings signs out", async () => {
    const jwt = `e30.${btoa(JSON.stringify({ sub: userA.id })).replace(/=+$/, "")}.sig`;
    (getToken as jest.Mock).mockResolvedValue(jwt);
    (readCachedUser as jest.Mock).mockResolvedValue(null);
    (api.me as jest.Mock).mockRejectedValue(new TypeError("Network request failed"));
    const rendered = await mount();

    await fireEvent.press(rendered.getByRole("button", { name: "settings.sign_out" }));
    await act(settle);

    expect(confirmDialog).toHaveBeenCalledWith(
      expect.objectContaining({ title: "settings.sign_out_confirm_title", destructive: true }),
    );
    expect(rendered.getByText("signed-out")).toBeTruthy();
    expect(rendered.queryByText("login.error_generic")).toBeNull();
    expect(clearToken).toHaveBeenCalledTimes(1);
    expect(clearSignedOutAccount).toHaveBeenCalledWith(userA.id, { keepDrafts: false });
    expect(clearOnboarded).toHaveBeenCalled();
    // The server forgets the session too, with the token the launch read.
    expect(logoutSession).toHaveBeenCalledWith(jwt, "refresh-a", null);
  });

  it("stays when the sign-out is cancelled", async () => {
    (readCachedUser as jest.Mock).mockResolvedValue(null);
    (api.me as jest.Mock).mockRejectedValue(new TypeError("Network request failed"));
    (confirmDialog as jest.Mock).mockResolvedValueOnce(false);
    const rendered = await mount();

    await fireEvent.press(rendered.getByRole("button", { name: "settings.sign_out" }));
    await act(settle);

    expect(rendered.getByText("login.error_generic")).toBeTruthy();
    expect(clearToken).not.toHaveBeenCalled();
  });

  it("opens the app when it is valid, and is never cleared", async () => {
    const rendered = await mount();

    expect(rendered.getByText("Alice")).toBeTruthy();
    expect(rendered.queryByRole("button", { name: "settings.sign_out" })).toBeNull();
    expect(clearToken).not.toHaveBeenCalled();
    expect(clearSignedOutAccount).not.toHaveBeenCalled();
    expect(reportCorruptSessionCleared).not.toHaveBeenCalled();
  });
});

it("rewrites the launch cache on every confirmed change: a token refresh's account, a merge", async () => {
  await mount();
  await act(async () => {});
  (writeCachedUser as jest.Mock).mockClear();
  const refresh = (setTokenRefreshHandler as jest.Mock).mock.calls.at(-1)[0];
  const lapsed = { ...userA, plan: "free" } as User;
  await act(async () => { refresh("access-a2", lapsed); });
  expect(writeCachedUser).toHaveBeenLastCalledWith(expect.objectContaining({ id: "account-a", plan: "free" }));
  // The store's plan sync merges only the plan's fields: the cache follows it too.
  await act(async () => { current.mergeUser({ plan: "pro" }); });
  expect(writeCachedUser).toHaveBeenLastCalledWith(expect.objectContaining({ plan: "pro" }));
});

// Review of #2614: Auto turned off, then the app killed while the save is out. The next launch
// painted, and sent, a model the server never stored.
it("writes a save's optimistic patch to the cache only once the server has answered", async () => {
  await mount();
  await act(async () => {});
  (writeCachedUser as jest.Mock).mockClear();
  const save = deferred<User>();
  (api.updateMe as jest.Mock).mockReturnValueOnce(save.promise);
  let pending!: Promise<void>;
  await act(async () => { pending = current.updateUser({ enabled_models: ["smart-chat"] }); });
  expect(current.user?.enabled_models).toEqual(["smart-chat"]);
  expect(writeCachedUser).not.toHaveBeenCalled();
  await act(async () => { save.resolve({ ...userA, enabled_models: ["smart-chat"] }); await pending; });
  expect(writeCachedUser).toHaveBeenLastCalledWith(expect.objectContaining({ enabled_models: ["smart-chat"] }));
});

it("a refused save leaves the cache on the last confirmed user", async () => {
  await mount();
  await act(async () => {});
  (writeCachedUser as jest.Mock).mockClear();
  const save = deferred<User>();
  (api.updateMe as jest.Mock).mockReturnValueOnce(save.promise);
  let pending!: Promise<void>;
  await act(async () => { pending = current.updateUser({ memory_enabled: false }).catch(() => {}); });
  await act(async () => { save.reject(new Error("offline")); await pending; });
  for (const [written] of (writeCachedUser as jest.Mock).mock.calls) {
    expect((written as User).memory_enabled).not.toBe(false);
  }
});

it("writes nothing back to the cache after a sign-out", async () => {
  await mount();
  await act(async () => {});
  (writeCachedUser as jest.Mock).mockClear();
  await act(async () => { await current.signOut(); });
  expect(writeCachedUser).not.toHaveBeenCalled();
});

