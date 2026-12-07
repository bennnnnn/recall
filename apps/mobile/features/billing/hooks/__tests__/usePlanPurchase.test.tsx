import { act, renderHook } from "@testing-library/react-native";

import { usePlanPurchase } from "@/features/billing/hooks/usePlanPurchase";
import type { PlanPackage } from "@/features/billing/model/purchases";
import type { PlanId } from "@/lib/plan";

// The welcome to Pro is due only from the plans page's own actions, for an account that was
// Free when the user tapped, once the server holds the plan the store sold.

const mockWelcome = jest.fn();
jest.mock("@/features/billing/model/proWelcome", () => ({
  welcomeToPro: (...args: unknown[]) => mockWelcome(...args),
}));
const mockPurchase = jest.fn();
const mockRestore = jest.fn();
jest.mock("@/features/billing/model/purchases", () => ({
  purchasePlanPackage: (...args: unknown[]) => mockPurchase(...args),
  restorePurchases: () => mockRestore(),
  isPurchaseCancelled: (error: { userCancelled?: boolean }) => error?.userCancelled === true,
  currentStoreTrial: async () => null,
}));
jest.mock("@/features/billing/model/trialReminder", () => ({
  canRemindTrialEnd: async () => false,
  remindBeforeTrialEnds: jest.fn(),
}));
jest.mock("@/lib/productAnalytics", () => ({ trackProductEvent: jest.fn() }));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));

const t = (key: string) => key;
const monthly = { plan: "pro", period: "monthly", priceString: "$7.99", price: 7.99, productId: "m", native: {} } as unknown as PlanPackage;
const trialMonthly = { ...monthly, trial: { count: 3, unit: "day", priceString: "$0.00" } } as PlanPackage;

async function purchaseHook(current: PlanId, synced: PlanId | null, account: string | null = "user-1") {
  const onClose = jest.fn();
  const syncSubscription = jest.fn(async () => synced);
  const hook = await renderHook(() =>
    usePlanPurchase({
      token: "tok",
      user: account ? { id: account, plan: current } : null,
      pending: null,
      canRemind: false,
      syncSubscription,
      onClose,
      t,
    }),
  );
  return { ...hook, onClose };
}

beforeEach(() => {
  jest.clearAllMocks();
});

it.each([
  ["a purchase", monthly, false],
  ["a trial start", trialMonthly, true],
])("welcomes a Free account to Pro after %s the server confirms", async (_label, pkg, trial) => {
  mockPurchase.mockResolvedValue("pro");
  const { result, onClose } = await purchaseHook("free", "pro");
  await act(async () => {
    await result.current.subscribe(pkg);
  });
  expect(onClose).toHaveBeenCalledTimes(1);
  expect(mockWelcome).toHaveBeenCalledWith("user-1", trial);
});

it("welcomes a Free account a restore turns Pro", async () => {
  mockRestore.mockResolvedValue("pro");
  const { result } = await purchaseHook("free", "pro");
  await act(async () => {
    await result.current.restore();
  });
  expect(mockWelcome).toHaveBeenCalledWith("user-1", false);
});

it("never welcomes an account that was already Pro (a restore on a new phone, an app update)", async () => {
  mockRestore.mockResolvedValue("pro");
  const { result, onClose } = await purchaseHook("pro", "pro");
  await act(async () => {
    await result.current.restore();
  });
  expect(onClose).toHaveBeenCalledTimes(1);
  expect(mockWelcome).not.toHaveBeenCalled();
});

it("waits for the server: a plan it has not seen yet brings no welcome", async () => {
  mockPurchase.mockResolvedValue("pro");
  const { result, onClose } = await purchaseHook("free", "free");
  await act(async () => {
    await result.current.subscribe(monthly);
  });
  expect(onClose).not.toHaveBeenCalled();
  expect(mockWelcome).not.toHaveBeenCalled();
});

it.each([
  ["a cancelled purchase", () => mockPurchase.mockRejectedValue({ userCancelled: true })],
  ["a purchase waiting for approval", () => mockPurchase.mockResolvedValue("pending")],
  ["a restore that finds nothing", () => mockRestore.mockResolvedValue("free")],
])("brings no welcome after %s", async (label, arrange) => {
  arrange();
  const { result } = await purchaseHook("free", "pro");
  await act(async () => {
    if (label.includes("restore")) await result.current.restore();
    else await result.current.subscribe(monthly);
  });
  expect(mockWelcome).not.toHaveBeenCalled();
});
