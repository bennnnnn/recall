import { act, fireEvent, render, within } from "@testing-library/react-native";

import { UpgradeSheet } from "@/features/billing/components/UpgradeSheet";
import { getPlanPackages } from "@/features/billing/model/purchases";
import { reportFailure } from "@/lib/sentry";

const mockSyncSubscription = jest.fn();
const mockReadPlan = jest.fn((_maxAgeMs: number) => undefined);
jest.mock("@/contexts/profileReread", () => ({
  PLANS_PROFILE_STALE_MS: 5_000,
  useRereadProfile: () => mockReadPlan,
}));
const mockSetUpStore = jest.fn(async () => undefined);
const mockRecheck = jest.fn(async () => undefined);
const mockPurchase = jest.fn();
const mockRestore = jest.fn();
let mockPurchasesConfigured = true;
// The store's set-up and a purchase held for approval, as purchases.ts keeps them.
const mockStoreReady = { value: "ready", listeners: new Set<() => void>() };
const mockPending = { value: null as string | null, listeners: new Set<() => void>() };
function setMockStore(store: { value: unknown; listeners: Set<() => void> }, value: unknown) {
  store.value = value;
  store.listeners.forEach((listener) => listener());
}
const mockTrack = jest.fn();
let mockUser: { plan: string } = { plan: "free" };

jest.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) =>
      options ? `${key} ${JSON.stringify(options)}` : key,
  }),
}));
jest.mock("@/ui/overlay/FullScreenModal", () => {
  const { View: RNView } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    FullScreenModal: ({ children, visible }: { children: React.ReactNode; visible?: boolean }) =>
      visible ? <RNView>{children}</RNView> : null,
  };
});
jest.mock("@/features/billing/hooks/useSubscriptionActions", () => ({
  useSubscriptionActions: () => ({
    token: "tok",
    user: mockUser,
    syncSubscription: mockSyncSubscription,
    devUpgrade: jest.fn(),
    setUpStore: mockSetUpStore,
  }),
}));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));
jest.mock("@/lib/productAnalytics", () => ({
  trackProductEvent: (...args: unknown[]) => mockTrack(...args),
}));
jest.mock("@/features/billing/model/purchases", () => ({
  isPurchasesConfigured: () => mockPurchasesConfigured,
  isPurchaseCancelled: (error: { userCancelled?: boolean }) => error?.userCancelled === true,
  BILLING_PERIODS: ["monthly", "yearly"],
  getPlanPackages: jest.fn(async () => ({
    packages: {
      monthly: { plan: "pro", period: "monthly", priceString: "$7.99", price: 7.99, currencyCode: "USD", productId: "recall_monthly", native: {} },
      yearly: { plan: "pro", period: "yearly", priceString: "$59.99", price: 59.99, currencyCode: "USD", productId: "recall_yearly", native: {} },
    },
    unavailable: false,
  })),
  purchasePlanPackage: (...args: unknown[]) => mockPurchase(...args),
  restorePurchases: (...args: unknown[]) => mockRestore(...args),
  isStoreReady: () => mockStoreReady.value === "ready",
  storeSetUpState: () => mockStoreReady.value,
  subscribeStoreReady: (listener: () => void) => {
    mockStoreReady.listeners.add(listener);
    return () => mockStoreReady.listeners.delete(listener);
  },
  recheckPendingPurchase: () => mockRecheck(),
  currentStoreTrial: () => mockStoreTrial(),
}));
const mockStoreTrial = jest.fn(async (): Promise<{ ends: Date } | null> => null);
const mockCanRemind = jest.fn(async () => true);
const mockRemind = jest.fn(async () => true);
jest.mock("@/features/billing/model/trialReminder", () => ({
  canRemindTrialEnd: () => mockCanRemind(),
  remindBeforeTrialEnds: (...args: unknown[]) => mockRemind(...(args as [])),
  trialAllowsReminder: (trial: { count: number; unit: string }) => trial.unit !== "day" || trial.count > 2,
}));
// The welcome to Pro has its own tests (usePlanPurchase, proWelcome, ProWelcome).
// No thanks is showing here: the trial reminder asks at once.
jest.mock("@/features/billing/model/proWelcome", () => ({ welcomeToPro: jest.fn(), afterProWelcome: async () => undefined }));
jest.mock("@/features/billing/model/heldPurchase", () => ({
  heldPurchase: () => mockPending.value,
  subscribeHeldPurchase: (listener: () => void) => {
    mockPending.listeners.add(listener);
    return () => mockPending.listeners.delete(listener);
  },
}));

type Screen = Awaited<ReturnType<typeof openSheet>>;

async function pick(screen: Screen, period: "monthly" | "yearly") {
  await act(async () => {
    fireEvent.press(screen.getByTestId(`upgrade-period-${period}`));
  });
}

/** Presses the page's one buy button, for the period picked (yearly to start). */
async function buy(screen: Screen) {
  await act(async () => {
    fireEvent.press(screen.getByTestId("upgrade-subscribe"));
  });
}

async function openSheet(source: "live_talk" | "welcome" | "nudge" | "settings" = "live_talk", onClose = jest.fn()) {
  const screen = await render(<UpgradeSheet visible onClose={onClose} source={source} />);
  await act(async () => {});
  return screen;
}

beforeEach(() => {
  mockSyncSubscription.mockReset();
  mockReadPlan.mockClear();
  mockPurchase.mockReset();
  mockRestore.mockReset();
  mockTrack.mockReset();
  mockPurchasesConfigured = true;
  mockStoreReady.value = "ready";
  mockPending.value = null;
  mockSetUpStore.mockClear();
  mockRecheck.mockClear();
  mockCanRemind.mockClear().mockResolvedValue(true);
  mockRemind.mockClear();
  mockStoreTrial.mockReset().mockResolvedValue(null);
  jest.mocked(getPlanPackages).mockClear();
  jest.mocked(reportFailure).mockClear();
  mockUser = { plan: "free" };
});

it("offers free users the one plan, monthly to start, with the store's prices and what a year saves", async () => {
  const screen = await openSheet();
  expect(screen.getByTestId("upgrade-period-monthly").props.accessibilityState.checked).toBe(true);
  expect(screen.getByText("$7.99upgrade.per_month_suffix")).toBeOnTheScreen();
  expect(screen.getByText("upgrade.renews_monthly")).toBeOnTheScreen();
  expect(screen.getByText("upgrade.due_today")).toBeOnTheScreen();
  // A month over four weeks: 7.99 / 4 = 1.9975, said as $2.00; no saving on the month.
  expect(screen.getByText('upgrade.price_per_week {"price":"$2.00"}')).toBeOnTheScreen();
  // 59.99 against 12 × 7.99 = 95.88: 37.4% less, said as 37 (never rounded up).
  expect(screen.getByText('upgrade.period_yearly_save {"percent":37}')).toBeOnTheScreen();
  await pick(screen, "yearly");
  expect(screen.getByText("$59.99upgrade.per_year_suffix")).toBeOnTheScreen();
  expect(screen.getByText("upgrade.renews_yearly")).toBeOnTheScreen();
  // A year over 52 weeks: 59.99 / 52 = 1.1537, said as $1.15, beside the year's saving.
  expect(screen.getByText('upgrade.price_per_week {"price":"$1.15"}')).toBeOnTheScreen();
  const order = JSON.stringify(screen.toJSON());
  expect(order.indexOf("upgrade.price_per_week")).toBeLessThan(order.indexOf("upgrade.due_today"));
  expect(mockTrack).toHaveBeenCalledWith("paywall_viewed", { source: "live_talk" });
});

it("names no saving when a year costs no less than twelve months", async () => {
  jest.mocked(getPlanPackages).mockResolvedValueOnce({
    packages: {
      monthly: { plan: "pro", period: "monthly", priceString: "$5", price: 5, productId: "m", native: {} as never },
      yearly: { plan: "pro", period: "yearly", priceString: "$60", price: 60, productId: "y", native: {} as never },
    },
    unavailable: false,
  });
  const screen = await openSheet();
  expect(screen.getByText("upgrade.period_yearly")).toBeOnTheScreen();
  expect(screen.queryByText(/upgrade\.period_yearly_save/)).toBeNull();
});

it("shows no period switch when the store sells one period", async () => {
  jest.mocked(getPlanPackages).mockResolvedValueOnce({
    packages: { monthly: { plan: "pro", period: "monthly", priceString: "$7.99", price: 7.99, productId: "m", native: {} as never } },
    unavailable: false,
  });
  const screen = await openSheet();
  expect(screen.queryByTestId("upgrade-period")).toBeNull();
  expect(screen.getByText("upgrade.renews_monthly")).toBeOnTheScreen();
});

it("says the store is unavailable, never an empty shop, and reads it again on Retry (CLAR-08)", async () => {
  jest.mocked(getPlanPackages).mockResolvedValueOnce({ packages: {}, unavailable: true });
  const screen = await openSheet();
  expect(screen.getByText("upgrade.store_unavailable")).toBeOnTheScreen();
  await act(async () => {
    fireEvent.press(screen.getByText("common.retry"));
  });
  expect(getPlanPackages).toHaveBeenCalledTimes(2);
  expect(screen.queryByText("upgrade.store_unavailable")).toBeNull();
  expect(screen.getByText("$7.99upgrade.per_month_suffix")).toBeOnTheScreen();
});

it("shows a subscriber their plan, with nothing to buy", async () => {
  mockUser = { plan: "pro" };
  const screen = await openSheet("welcome");
  expect(screen.getByText('upgrade.current_plan {"plan":"plans.pro"}')).toBeOnTheScreen();
  expect(screen.queryByTestId("upgrade-subscribe")).toBeNull();
  expect(screen.queryByTestId("upgrade-period")).toBeNull();
  // Restore stays: a subscriber on a new phone finds their purchase there.
  expect(screen.getByText("upgrade.restore")).toBeOnTheScreen();
});

it("puts Restore at the top left and Close at the top right, above the page (the owner, 2026-12-17)", async () => {
  const screen = await openSheet();
  const order = JSON.stringify(screen.toJSON());
  expect(order.indexOf("upgrade-restore")).toBeLessThan(order.indexOf("upgrade-close"));
  expect(order.indexOf("upgrade-close")).toBeLessThan(order.indexOf("upgrade.plan_title"));
  // Not again among the links under the button.
  expect(screen.getAllByText("upgrade.restore")).toHaveLength(1);
});

it("buys the picked period, then asks the server to re-read the store", async () => {
  mockPurchase.mockResolvedValue("pro");
  mockSyncSubscription.mockResolvedValue("pro");
  const screen = await openSheet();
  await pick(screen, "yearly");
  await buy(screen);
  expect(mockPurchase.mock.calls[0][0].period).toBe("yearly");
  expect(mockSyncSubscription).toHaveBeenCalledTimes(1);
  expect(mockTrack).toHaveBeenCalledWith("purchase_succeeded", { plan: "pro" });
});

it("does not call a paid purchase failed when only the server refresh fails", async () => {
  mockPurchase.mockResolvedValue("pro");
  mockSyncSubscription.mockRejectedValue(new Error("503"));
  const screen = await openSheet();
  await buy(screen);
  expect(screen.queryByText("upgrade.purchase_failed")).toBeNull();
  // They paid: it is said as news, never in the error's red.
  expect(screen.getByTestId("upgrade-sync-pending")).toHaveTextContent("upgrade.sync_pending");
  expect(screen.queryByTestId("upgrade-error")).toBeNull();
  expect(reportFailure).toHaveBeenCalledWith("purchase_sync", expect.any(Error));
});

it("reports a store purchase that failed, but not one the shopper cancelled", async () => {
  const failure = Object.assign(new Error("store said no"), { code: "PURCHASE_NOT_ALLOWED" });
  mockPurchase.mockRejectedValueOnce(failure).mockRejectedValueOnce({ userCancelled: true });
  const screen = await openSheet();
  await buy(screen);
  expect(screen.getByText("upgrade.purchase_failed")).toBeOnTheScreen();
  await buy(screen);
  expect(reportFailure).toHaveBeenCalledTimes(1);
  expect(reportFailure).toHaveBeenCalledWith("purchase", failure);
});

it("says a failed purchase to a screen reader as it appears", async () => {
  const { AccessibilityInfo, Platform } = jest.requireActual<typeof import("react-native")>("react-native");
  jest.replaceProperty(Platform, "OS", "ios");
  const announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility").mockImplementation(() => undefined);
  mockPurchase.mockRejectedValueOnce(Object.assign(new Error("store said no"), { code: "PURCHASE_NOT_ALLOWED" }));
  const screen = await openSheet();
  await buy(screen);
  expect(announce).toHaveBeenCalledWith("upgrade.purchase_failed");
  expect(screen.getByTestId("upgrade-error").props.accessibilityRole).toBe("alert");
  announce.mockRestore();
});

it("never unlocks on the client when the store did not grant the plan", async () => {
  mockPurchase.mockResolvedValue("free");
  const screen = await openSheet();
  await buy(screen);
  expect(screen.getByText("upgrade.purchase_failed")).toBeOnTheScreen();
  expect(mockSyncSubscription).not.toHaveBeenCalled();
});

it("shows nothing when the shopper cancels the store sheet", async () => {
  mockPurchase.mockRejectedValue({ userCancelled: true });
  const screen = await openSheet();
  await buy(screen);
  expect(screen.queryByText("upgrade.purchase_failed")).toBeNull();
  expect(mockSyncSubscription).not.toHaveBeenCalled();
  expect(mockTrack).toHaveBeenCalledWith("purchase_failed", { plan: "pro", reason: "cancelled" });
});

it("says the store is unavailable to a restore it cannot make yet, and reports nothing", async () => {
  mockStoreReady.value = "waiting";
  const screen = await openSheet();
  await act(async () => {
    fireEvent.press(screen.getByText("upgrade.restore"));
  });
  expect(screen.getByText("upgrade.store_unavailable")).toBeOnTheScreen();
  expect(mockRestore).not.toHaveBeenCalled();
  expect(reportFailure).not.toHaveBeenCalled();
});

it("reports a restore that failed", async () => {
  const failure = new Error("restore failed");
  mockRestore.mockRejectedValue(failure);
  const screen = await openSheet();
  await act(async () => {
    fireEvent.press(screen.getByText("upgrade.restore"));
  });
  expect(screen.getByText("upgrade.purchase_failed")).toBeOnTheScreen();
  expect(reportFailure).toHaveBeenCalledWith("purchase_restore", failure);
});

it("restore with nothing to restore says so and keeps the plan", async () => {
  mockRestore.mockResolvedValue("free");
  const screen = await openSheet();
  await act(async () => {
    fireEvent.press(screen.getByText("upgrade.restore"));
  });
  expect(screen.getByText("upgrade.restore_empty")).toBeOnTheScreen();
  expect(mockSyncSubscription).not.toHaveBeenCalled();
});

it("restore that finds a plan refreshes the server plan", async () => {
  mockRestore.mockResolvedValue("pro");
  mockSyncSubscription.mockResolvedValue("pro");
  const onClose = jest.fn();
  const screen = await openSheet("live_talk", onClose);
  await act(async () => {
    fireEvent.press(screen.getByText("upgrade.restore"));
  });
  expect(mockSyncSubscription).toHaveBeenCalledTimes(1);
  expect(onClose).toHaveBeenCalledTimes(1);
});

// The store sold Pro but the server's read of it still says Free (its webhook behind, a sandbox
// purchase on an account the store does not count): the page closed onto a Free account.
it.each([
  ["a purchase", "buy"],
  ["a restore", "restore"],
])("stays open and says the plan is on its way when the server has not seen %s yet", async (_label, how) => {
  mockPurchase.mockResolvedValue("pro");
  mockRestore.mockResolvedValue("pro");
  mockSyncSubscription.mockResolvedValue("free");
  const onClose = jest.fn();
  const screen = await openSheet("live_talk", onClose);
  if (how === "buy") await buy(screen);
  else {
    await act(async () => {
      fireEvent.press(screen.getByText("upgrade.restore"));
    });
  }
  expect(mockSyncSubscription).toHaveBeenCalledTimes(1);
  expect(onClose).not.toHaveBeenCalled();
  expect(screen.getByText("upgrade.sync_pending")).toBeOnTheScreen();
  expect(reportFailure).not.toHaveBeenCalled();
});

it("closes once the server holds the plan the store sold", async () => {
  mockPurchase.mockResolvedValue("pro");
  mockSyncSubscription.mockResolvedValue("pro");
  const onClose = jest.fn();
  const screen = await openSheet("live_talk", onClose);
  await buy(screen);
  expect(onClose).toHaveBeenCalledTimes(1);
  expect(screen.queryByText("upgrade.sync_pending")).toBeNull();
});

// A refusal from a plan the phone's copy no longer matches (a Pro that lapsed) opened a page
// with nothing to buy: each opening reads the account again, and the page follows it.
it("reads the account again each time it opens, and offers Pro to a lapsed Pro", async () => {
  mockUser = { plan: "pro" };
  mockReadPlan.mockImplementationOnce(() => {
    mockUser = { plan: "free" };
  });
  const onClose = jest.fn();
  const screen = await render(<UpgradeSheet visible onClose={onClose} source="voice" />);
  await act(async () => {});
  expect(mockReadPlan).toHaveBeenCalledTimes(1);
  expect(mockReadPlan).toHaveBeenCalledWith(5_000);
  // The hook re-renders with the account it read.
  await screen.rerender(<UpgradeSheet visible onClose={onClose} source="voice" />);
  expect(screen.getByTestId("upgrade-subscribe")).toBeOnTheScreen();
  await screen.rerender(<UpgradeSheet visible={false} onClose={onClose} source="voice" />);
  await screen.rerender(<UpgradeSheet visible onClose={onClose} source="voice" />);
  await act(async () => {});
  expect(mockReadPlan).toHaveBeenCalledTimes(2);
});

it("sells what Pro adds, never a count or a model's name: five benefits, with the rest available in place", async () => {
  const screen = await openSheet();
  expect(screen.getByText('upgrade.plan_title {"plan":"plans.pro"}')).toBeOnTheScreen();
  expect(screen.getByText("upgrade.benefit_chat")).toBeOnTheScreen();
  expect(screen.queryByText("settings.web_search")).toBeNull();
  expect(screen.queryByText("upgrade.benefit_storage")).toBeNull();
  await act(async () => {
    fireEvent.press(screen.getByText('upgrade.see_all_benefits {"plan":"plans.pro"}'));
  });
  const all = within(screen.getByTestId("upgrade-benefits"));
  const adds = ["chat", "more_images", "documents", "transcription", "read_aloud", "storage"];
  for (const name of adds) {
    expect(all.getByText(`upgrade.benefit_${name}`)).toBeOnTheScreen();
  }
  expect(all.getByText("settings.web_search")).toBeOnTheScreen();
  expect(all.getByText("settings.image_search")).toBeOnTheScreen();
  expect(all.getByText("upgrade.benefit_live")).toBeOnTheScreen();
  expect(all.getByText("upgrade.tool_calculator")).toBeOnTheScreen();
  expect(all.getByText("upgrade.tool_scanner")).toBeOnTheScreen();
  for (const free of ["upgrade.benefit_maths", "upgrade.benefit_scanner", "upgrade.benefit_pdf"]) {
    expect(screen.queryByText(free)).toBeNull();
  }
  expect(screen.queryByText(/model/i)).toBeNull();
  await act(() => fireEvent.press(screen.getByText("common.show_less")));
  expect(screen.queryByText("upgrade.benefit_storage")).toBeNull();
});

it("says a release built without the store cannot sell, instead of a page with no button", async () => {
  mockPurchasesConfigured = false;
  const dev = (globalThis as unknown as { __DEV__: boolean }).__DEV__;
  (globalThis as unknown as { __DEV__: boolean }).__DEV__ = false;
  try {
    const screen = await openSheet();
    expect(screen.getByText("upgrade.store_not_in_build")).toBeOnTheScreen();
    expect(screen.queryByText("upgrade.restore")).toBeNull();
  } finally {
    (globalThis as unknown as { __DEV__: boolean }).__DEV__ = dev;
  }
});

it("says nothing of the store in a development build", async () => {
  mockPurchasesConfigured = false;
  const screen = await openSheet();
  expect(screen.queryByText("upgrade.store_not_in_build")).toBeNull();
});

it("shows a development build example prices, so the page can be seen whole", async () => {
  mockPurchasesConfigured = false;
  const screen = await openSheet();
  // $79.99 a year against 12 × $8.99: 25.9% less.
  expect(screen.getByText('upgrade.period_yearly_save {"percent":25}')).toBeOnTheScreen();
  expect(screen.getByText('upgrade.start_trial_day {"count":3}')).toBeOnTheScreen();
  // It still cannot sell: the button is the development switch, never a store purchase.
  expect(screen.queryByTestId("upgrade-subscribe")).toBeNull();
  expect(getPlanPackages).not.toHaveBeenCalled();
});

it.each(["welcome", "nudge"] as const)("an offer the user did not ask for (%s) has no Continue with Free: the cross keeps Free", async (source) => {
  const onClose = jest.fn();
  const screen = await openSheet(source, onClose);
  expect(mockTrack).toHaveBeenCalledWith("paywall_viewed", { source });
  expect(screen.queryByText("upgrade.continue_free")).toBeNull();
  fireEvent.press(screen.getByTestId("upgrade-close"));
  expect(onClose).toHaveBeenCalled();
});

it("closes from the cross", async () => {
  const onClose = jest.fn();
  const screen = await openSheet("settings", onClose);
  fireEvent.press(screen.getByTestId("upgrade-close"));
  expect(onClose).toHaveBeenCalled();
});

it("waits for the store to be set up before reading it, never saying it is unavailable", async () => {
  mockStoreReady.value = "waiting";
  const screen = await openSheet();
  expect(getPlanPackages).not.toHaveBeenCalled();
  expect(screen.queryByText("upgrade.store_unavailable")).toBeNull();
  expect(screen.getByTestId("upgrade-subscribe").props.accessibilityState.busy).toBe(true);
  await act(async () => {
    setMockStore(mockStoreReady, "ready");
  });
  expect(getPlanPackages).toHaveBeenCalledTimes(1);
  expect(screen.getByText("$7.99upgrade.per_month_suffix")).toBeOnTheScreen();
});

it("says at once that the store is unavailable when its login failed, and Retry logs in again", async () => {
  mockStoreReady.value = "failed";
  const screen = await openSheet();
  expect(screen.getByText("upgrade.store_unavailable")).toBeOnTheScreen();
  expect(getPlanPackages).not.toHaveBeenCalled();
  await fireEvent.press(screen.getByText("common.retry"));
  expect(mockSetUpStore).toHaveBeenCalledTimes(1);
  await act(async () => {
    setMockStore(mockStoreReady, "ready");
  });
  expect(screen.queryByText("upgrade.store_unavailable")).toBeNull();
  expect(getPlanPackages).toHaveBeenCalledTimes(1);
});

it("says the store is unavailable when its set-up never came, and Retry sets it up again", async () => {
  // /auth/me failed at launch, or the set-up hung: the store has not been set up.
  jest.useFakeTimers();
  try {
    mockStoreReady.value = "waiting";
    const screen = await openSheet();
    expect(screen.queryByText("upgrade.store_unavailable")).toBeNull();
    await act(async () => {
      jest.advanceTimersByTime(8_000);
    });
    expect(screen.getByText("upgrade.store_unavailable")).toBeOnTheScreen();
    await act(async () => {
      fireEvent.press(screen.getByText("common.retry"));
    });
    expect(mockSetUpStore).toHaveBeenCalledTimes(1);
    // Confirmed: the store is set up and read.
    await act(async () => {
      setMockStore(mockStoreReady, "ready");
    });
    expect(getPlanPackages).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("upgrade.store_unavailable")).toBeNull();
    expect(screen.getByText("$7.99upgrade.per_month_suffix")).toBeOnTheScreen();
  } finally {
    jest.useRealTimers();
  }
});

it("reads a held purchase again as the page opens", async () => {
  await openSheet();
  expect(mockRecheck).toHaveBeenCalledTimes(1);
});

it("says a purchase waiting for approval is pending, and offers no second one", async () => {
  mockPurchase.mockImplementation(async () => {
    setMockStore(mockPending, "pro");
    return "pending";
  });
  const screen = await openSheet();
  await buy(screen);
  expect(screen.getByText("upgrade.purchase_pending")).toBeOnTheScreen();
  expect(screen.queryByText("upgrade.purchase_failed")).toBeNull();
  expect(mockTrack).not.toHaveBeenCalledWith("purchase_failed", expect.anything());
  expect(mockSyncSubscription).not.toHaveBeenCalled();
  expect(screen.getByTestId("upgrade-subscribe").props.accessibilityState.disabled).toBe(true);
  // The other period is no way round it: still one purchase.
  await pick(screen, "yearly");
  await buy(screen);
  expect(mockPurchase).toHaveBeenCalledTimes(1);
  // Approved: the store lands the plan and the page sells again.
  await act(async () => {
    setMockStore(mockPending, null);
  });
  expect(screen.queryByText("upgrade.purchase_pending")).toBeNull();
});

it("shows a pending purchase when the page opens again", async () => {
  mockPending.value = "pro";
  const screen = await openSheet();
  expect(screen.getByText("upgrade.purchase_pending")).toBeOnTheScreen();
  await buy(screen);
  expect(mockPurchase).not.toHaveBeenCalled();
});

it("shows today's payment and the renewal's day under the plan", async () => {
  const screen = await openSheet();
  expect(screen.getByText("upgrade.due_today")).toBeOnTheScreen();
  expect(screen.getByText(/^upgrade\.renews_on /)).toBeOnTheScreen();
  expect(screen.queryByText(/^upgrade\.start_trial/)).toBeNull();
  expect(screen.queryByText("upgrade.trial_reminder")).toBeNull();
});

const TRIAL_YEAR = {
  packages: {
    yearly: {
      plan: "pro" as const,
      period: "yearly" as const,
      priceString: "$59.99",
      price: 59.99,
      currencyCode: "USD",
      productId: "recall_yearly",
      native: {} as never,
      trial: { count: 3, unit: "day" as const, priceString: "$0.00" },
    },
  },
  unavailable: false,
};

it("offers a free trial only when the store gives this account one", async () => {
  jest.mocked(getPlanPackages).mockResolvedValueOnce(TRIAL_YEAR);
  const screen = await openSheet();
  // The button names the trial (the owner, 2026-11-24); no "3 days free, then …" line above the
  // price (the owner, 2026-12-17).
  expect(screen.getByText('upgrade.start_trial_day {"count":3}')).toBeOnTheScreen();
  expect(screen.queryByText(/^upgrade\.trial_then_price/)).toBeNull();
  // The trial is named once in the plan card: no tag beside "Due today" repeats it.
  expect(screen.queryByText('upgrade.trial_day {"count":3}')).toBeNull();
  expect(screen.getByText("$0.00")).toBeOnTheScreen();
  expect(screen.getByText(/^upgrade\.due_on /)).toBeOnTheScreen();
  expect(screen.getByText("upgrade.trial_reminder")).toBeOnTheScreen();
  expect(screen.getByText("$59.99upgrade.per_year_suffix")).toBeOnTheScreen();
  const order = JSON.stringify(screen.toJSON());
  expect(order.indexOf("upgrade.due_today")).toBeLessThan(order.indexOf("$0.00"));
  expect(order.indexOf("upgrade.start_trial_day")).toBeLessThan(order.indexOf("upgrade.trial_reminder"));
  expect(order.indexOf("upgrade.trial_reminder")).toBeLessThan(order.indexOf("upgrade.renews_yearly"));
  expect(order.indexOf("upgrade.renews_yearly")).toBeLessThan(order.indexOf("privacy.title"));
  // The year's price per week, in the store's currency.
  expect(screen.getByText('upgrade.price_per_week {"price":"$1.15"}')).toBeOnTheScreen();
});

it("promises no reminder where notifications are turned off", async () => {
  jest.mocked(getPlanPackages).mockResolvedValueOnce(TRIAL_YEAR);
  mockCanRemind.mockResolvedValue(false);
  const screen = await openSheet();
  expect(screen.getByText('upgrade.start_trial_day {"count":3}')).toBeOnTheScreen();
  expect(screen.queryByText("upgrade.trial_reminder")).toBeNull();
});

it("sets the reminder as a trial starts, for the end the store gives the trial", async () => {
  jest.mocked(getPlanPackages).mockResolvedValueOnce(TRIAL_YEAR);
  mockPurchase.mockResolvedValue("pro");
  mockSyncSubscription.mockResolvedValue("pro");
  // The store's expiry, not this phone's clock plus three days.
  const storeEnds = new Date(Date.UTC(2026, 11, 3, 15, 0));
  mockStoreTrial.mockResolvedValue({ ends: storeEnds });
  const screen = await openSheet();
  await buy(screen);
  await act(async () => {});
  expect(mockRemind).toHaveBeenCalledTimes(1);
  expect(mockRemind.mock.calls[0]).toEqual([storeEnds, "$59.99upgrade.per_year_suffix"]);
});

it("sets no reminder when the store holds no trial for the purchase", async () => {
  jest.mocked(getPlanPackages).mockResolvedValueOnce(TRIAL_YEAR);
  mockPurchase.mockResolvedValue("pro");
  mockSyncSubscription.mockResolvedValue("pro");
  const screen = await openSheet();
  await buy(screen);
  await act(async () => {});
  expect(mockRemind).not.toHaveBeenCalled();
});

it("offers a paid subscription when the offer has no trial", async () => {
  const screen = await openSheet();
  expect(screen.queryByText(/^upgrade\.trial_(day|week|month|year) /)).toBeNull();
  expect(screen.getByTestId("upgrade-subscribe")).toHaveTextContent('upgrade.subscribe_plan {"plan":"plans.pro"}');
});

it("sets no reminder it did not promise, where notifications cannot arrive", async () => {
  jest.mocked(getPlanPackages).mockResolvedValueOnce(TRIAL_YEAR);
  mockCanRemind.mockResolvedValue(false);
  mockPurchase.mockResolvedValue("pro");
  mockSyncSubscription.mockResolvedValue("pro");
  const screen = await openSheet();
  await buy(screen);
  expect(mockSyncSubscription).toHaveBeenCalledTimes(1);
  expect(mockRemind).not.toHaveBeenCalled();
});

it("sets no reminder for a purchase with no trial", async () => {
  mockPurchase.mockResolvedValue("pro");
  mockSyncSubscription.mockResolvedValue("pro");
  const screen = await openSheet();
  await buy(screen);
  expect(mockRemind).not.toHaveBeenCalled();
});
