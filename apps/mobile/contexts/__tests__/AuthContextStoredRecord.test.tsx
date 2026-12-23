// The launch over the real credential store (lib/auth/session.ts): what is in the
// keychain decides between opening the app, the sign-in and "error + Retry".
import { Text } from "react-native";
import { act, fireEvent, render } from "@testing-library/react-native";

import { AuthProvider, useAuth } from "@/contexts/AuthContext";
import { api, type User } from "@/lib/api";

const mockKeychain = new Map<string, string>();
const mockGetItem = jest.fn(async (key: string) => mockKeychain.get(key) ?? null);

// The failure shell's connection check (review of #3197: unmocked, it answered "online" through
// its import's failure).
const mockConnectivity = jest.fn(async () => "online");
jest.mock("@/lib/network/probe", () => ({
  resolveConnectivity: () => mockConnectivity(),
  onLinkChange: () => () => {},
}));
jest.mock("expo-secure-store", () => ({
  getItemAsync: (key: string) => mockGetItem(key),
  setItemAsync: jest.fn(async (key: string, value: string) => {
    mockKeychain.set(key, value);
  }),
  deleteItemAsync: jest.fn(async (key: string) => {
    mockKeychain.delete(key);
  }),
}));
jest.mock("@/lib/onboarding", () => ({
  getOnboarded: jest.fn(async () => true), setOnboarded: jest.fn(), clearOnboarded: jest.fn(),
}));
jest.mock("@/lib/api", () => ({
  api: { me: jest.fn(), updateMe: jest.fn() },
  loginWithGoogle: jest.fn(), loginWithApple: jest.fn(), loginWithDev: jest.fn(),
  setTokenRefreshHandler: jest.fn(),
  setUnauthorizedHandler: jest.fn(), setConsentRequiredHandler: jest.fn(),
}));
// The stored token expired (`mockExpired`): it is refreshed first, and the refresh may answer with
// the account (`mockRefreshedAccount`, by the token it issued).
let mockExpired = false;
const mockRefreshedAccount = jest.fn((_token: string | null): User | null => null);
jest.mock("@/lib/api/client", () => ({
  accessTokenNeedsRefresh: () => mockExpired,
  freshAccessToken: jest.fn(async () => "access-a2"),
  refreshedAccount: (token: string | null) => mockRefreshedAccount(token),
}));
jest.mock("@/lib/auth/cachedUser", () => ({
  cachedUserMatchesToken: jest.fn(() => true),
  readCachedUser: jest.fn(async () => null), writeCachedUser: jest.fn(), clearCachedUser: jest.fn(),
  mergeCachedUser: (value: User) => value,
}));
jest.mock("@/lib/theme/colors", () => ({ useTheme: () => ({ bg: "white", primary: "blue" }) }));
jest.mock("@/lib/i18n", () => ({ ensureLocale: jest.fn() }));
jest.mock("@/contexts/useBootstrapSync", () => ({ useBootstrapSync: jest.fn() }));
jest.mock("@/lib/auth/apple", () => ({ signInWithAppleCredentials: jest.fn() }));
jest.mock("@/lib/auth/google", () => ({ signInWithGoogleIdToken: jest.fn(), signOutGoogle: jest.fn() }));
jest.mock("@/lib/auth/signOutCleanup", () => ({ clearSignedOutAccount: jest.fn(async () => undefined) }));
jest.mock("@/lib/storage/syncRecords", () => ({ forgetSyncRecords: jest.fn(async () => undefined) }));
jest.mock("@/features/notifications/model/pushNotifications", () => ({ devicePushToken: jest.fn(async () => null) }));
jest.mock("@/lib/auth/pendingLogout", () => ({
  endServerSession: jest.fn(async () => undefined),
  watchPendingLogouts: jest.fn(() => () => {}),
}));

const SESSION_KEY = "recall_session_v1";
const alice = { id: "account-a", name: "Alice", locale: "en" } as User;

function Probe() {
  return <Text>{useAuth().user?.name ?? "signed-out"}</Text>;
}

beforeEach(() => {
  jest.clearAllMocks();
  mockExpired = false;
  mockRefreshedAccount.mockImplementation(() => null);
  mockKeychain.clear();
  (api.me as jest.Mock).mockResolvedValue(alice);
});

it("opens the app from a valid record", async () => {
  mockKeychain.set(SESSION_KEY, JSON.stringify({ accessToken: "access-a", refreshToken: "refresh-a" }));
  const rendered = await render(<AuthProvider><Probe /></AuthProvider>);

  expect(rendered.getByText("Alice")).toBeTruthy();
  expect(mockKeychain.get(SESSION_KEY)).toContain("access-a");
});

// Most launches come more than the token's hour after the last: the refresh's own account answer
// opens the app, with no /auth/me after it (review of #3197).
it("opens with the account the launch's refresh answered, reading /auth/me no more", async () => {
  mockKeychain.set(SESSION_KEY, JSON.stringify({ accessToken: "access-a", refreshToken: "refresh-a" }));
  mockExpired = true;
  mockRefreshedAccount.mockImplementation((token) => (token === "access-a2" ? { ...alice, name: "Alice B" } : null));
  const rendered = await render(<AuthProvider><Probe /></AuthProvider>);

  expect(await rendered.findByText("Alice B")).toBeTruthy();
  expect(mockRefreshedAccount).toHaveBeenCalledWith("access-a2");
  expect(api.me).not.toHaveBeenCalled();
});

it("clears a record cut short and opens on sign-in, where Retry once led nowhere", async () => {
  mockKeychain.set(SESSION_KEY, '{"accessToken":"access-a","refre');
  const rendered = await render(<AuthProvider><Probe /></AuthProvider>);
  await act(async () => {
    for (let i = 0; i < 10; i += 1) await Promise.resolve();
  });

  expect(rendered.queryByRole("button", { name: "common.retry" })).toBeNull();
  expect(rendered.getByText("signed-out")).toBeTruthy();
  expect(mockKeychain.get(SESSION_KEY)).toBe("null");
  expect(api.me).not.toHaveBeenCalled();
});

it("keeps a valid record while the server is unreachable", async () => {
  mockKeychain.set(SESSION_KEY, JSON.stringify({ accessToken: "access-a", refreshToken: "refresh-a" }));
  (api.me as jest.Mock).mockRejectedValueOnce(new TypeError("Network request failed"));
  mockConnectivity.mockResolvedValueOnce("api_unreachable");
  const rendered = await render(<AuthProvider><Probe /></AuthProvider>);

  expect(await rendered.findByText("common.api_unreachable")).toBeTruthy();
  expect(mockKeychain.get(SESSION_KEY)).toContain("access-a");

  await fireEvent.press(rendered.getByRole("button", { name: "common.retry" }));
  expect(rendered.getByText("Alice")).toBeTruthy();
  expect(mockKeychain.get(SESSION_KEY)).toContain("access-a");
});
