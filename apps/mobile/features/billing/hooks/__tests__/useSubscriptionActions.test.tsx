import { renderHook } from "@testing-library/react-native";

import { useSubscriptionActions } from "@/features/billing/hooks/useSubscriptionActions";
import { configurePurchases } from "@/features/billing/model/purchases";
import { reportFailure } from "@/lib/sentry";

// The plans sheet's Retry when the store was never set up: an account the server never
// confirmed (a launch offline) is read again; a confirmed one whose set-up hung is set up again.

const mockRefreshUser = jest.fn(async (..._args: unknown[]): Promise<unknown> => null);
let mockAuth: { profileValidated: boolean; user: { id: string } | null } = { profileValidated: false, user: null };
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ token: "tok", refreshUser: mockRefreshUser, ...mockAuth }),
}));
jest.mock("@/features/billing/model/purchases", () => ({ configurePurchases: jest.fn(async () => undefined) }));
jest.mock("@/lib/api", () => ({ api: { syncSubscription: jest.fn() } }));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));

beforeEach(() => {
  jest.clearAllMocks();
});

it("reads the account again when the server never confirmed it", async () => {
  mockAuth = { profileValidated: false, user: { id: "user-1" } };
  const { result } = await renderHook(() => useSubscriptionActions());
  await result.current.setUpStore();
  expect(mockRefreshUser).toHaveBeenCalledTimes(1);
  expect(configurePurchases).not.toHaveBeenCalled();
});

it("sets the store up again for a confirmed account whose set-up hung", async () => {
  mockAuth = { profileValidated: true, user: { id: "user-1" } };
  const { result } = await renderHook(() => useSubscriptionActions());
  await result.current.setUpStore();
  expect(configurePurchases).toHaveBeenCalledWith("user-1");
  expect(mockRefreshUser).not.toHaveBeenCalled();
});

it("says the plan the server holds after a sync, so the plans page closes only on it", async () => {
  mockAuth = { profileValidated: true, user: { id: "user-1" } };
  const { result } = await renderHook(() => useSubscriptionActions());
  mockRefreshUser.mockResolvedValueOnce({ id: "user-1", plan: "free" });
  await expect(result.current.syncSubscription()).resolves.toBe("free");
  mockRefreshUser.mockResolvedValueOnce({ id: "user-1", plan: "pro" });
  await expect(result.current.syncSubscription()).resolves.toBe("pro");
  // The session changed under the read: no plan to say.
  mockRefreshUser.mockResolvedValueOnce(null);
  await expect(result.current.syncSubscription()).resolves.toBeNull();
});

it("reads the account for the plans page, and keeps the page on a failed read", async () => {
  mockAuth = { profileValidated: true, user: { id: "user-1" } };
  const { result } = await renderHook(() => useSubscriptionActions());
  await result.current.readPlan();
  expect(mockRefreshUser).toHaveBeenCalledWith();
  const failure = new Error("503");
  mockRefreshUser.mockRejectedValueOnce(failure);
  await expect(result.current.readPlan()).resolves.toBeUndefined();
  expect(reportFailure).toHaveBeenCalledWith("paywall_load", failure);
});
