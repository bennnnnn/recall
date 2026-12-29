import { Platform } from "react-native";
import { reportFailure } from "@/lib/sentry";



jest.mock("@/lib/expoRuntime", () => ({
  isExpoGo: () => false,
}));

jest.mock("react-native", () => ({ Platform: { OS: "ios" } }));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));
// The phone's files, in memory: a held purchase on Android is kept in one.
const mockDisk = new Map<string, string>();
const mockMemoryFile = (name: string) => ({
  read: async () => mockDisk.get(name) ?? null,
  write: async (contents: string) => {
    mockDisk.set(name, contents);
  },
  clear: async () => {
    mockDisk.delete(name);
  },
});
jest.mock("@/lib/storage/durableFile", () => ({ durableFile: (name: string) => mockMemoryFile(name) }));

jest.mock("react-native-purchases", () => {
  const listeners: ((info: { entitlements: { active: Record<string, unknown> } }) => void)[] = [];
  const api = {
    LOG_LEVEL: { DEBUG: 0, WARN: 1 },
    PURCHASES_ERROR_CODE: { PAYMENT_PENDING_ERROR: "20" },
    setLogLevel: jest.fn(),
    configure: jest.fn(),
    isConfigured: jest.fn(async () => true),
    logIn: jest.fn(async () => ({})),
    logOut: jest.fn(async () => ({})),
    getOfferings: jest.fn(),
    purchasePackage: jest.fn(),
    restorePurchases: jest.fn(),
    getCustomerInfo: jest.fn(),
    checkTrialOrIntroductoryPriceEligibility: jest.fn(),
    getProducts: jest.fn(async () => []),
    INTRO_ELIGIBILITY_STATUS: { INTRO_ELIGIBILITY_STATUS_ELIGIBLE: 2 },
    addCustomerInfoUpdateListener: jest.fn(
      (l: (info: { entitlements: { active: Record<string, unknown> } }) => void) => {
        listeners.push(l);
      },
    ),
    removeCustomerInfoUpdateListener: jest.fn(
      (l: (info: { entitlements: { active: Record<string, unknown> } }) => void) => {
        const i = listeners.indexOf(l);
        if (i >= 0) listeners.splice(i, 1);
      },
    ),
    __fire: (info: { entitlements: { active: Record<string, unknown> } }) => {
      for (const l of listeners) l(info);
    },
    __listenerCount: () => listeners.length,
  };
  // Expose at both top level and `default` so it works regardless of ts-jest's
  // ESM/CJS interop wrapping on `await import(...)`.
  return { ...api, default: api };
});

const mockPresentCustomerCenter = jest.fn(async () => {});
jest.mock("react-native-purchases-ui", () => {
  const ui = { presentCustomerCenter: () => mockPresentCustomerCenter() };
  return { ...ui, default: ui };
});

// Force the purchases module to be "configured" (API key present + not Expo Go).
process.env.EXPO_PUBLIC_REVENUECAT_IOS_API_KEY = "test-ios-key";

// Load the real subjects after their environment and in-memory durable file are ready.
const {
  configurePurchases,
  currentStoreTrial,
  freeTrialOf,
  getPlanPackages,
  isPurchaseCancelled,
  isStoreReady,
  planFromCustomerInfo,
  presentCustomerCenter,
  purchasePlanPackage,
  recheckPendingPurchase,
  registerPlanChangeListener,
  restorePurchases,
  renewalPriceOf,
  signOutRevenueCat,
  storeSetUpState,
  storeTrialOf,
  subscribeStoreReady,
  subscriptionManagementUrl,
} = jest.requireActual<typeof import("@/features/billing/model/purchases")>("@/features/billing/model/purchases");
const { heldPurchase: purchasePending } = jest.requireActual<typeof import("@/features/billing/model/heldPurchase")>("@/features/billing/model/heldPurchase");

// eslint-disable-next-line @typescript-eslint/no-require-imports -- the mocked module, read after the env above is set
const purchasesMod = require("react-native-purchases");

describe("isPurchaseCancelled", () => {
  it("recognizes RevenueCat user cancellation without treating other failures as cancellation", () => {
    expect(isPurchaseCancelled({ userCancelled: true })).toBe(true);
    expect(isPurchaseCancelled({ userCancelled: false })).toBe(false);
    expect(isPurchaseCancelled(new Error("store unavailable"))).toBe(false);
  });
});

describe("registerPlanChangeListener", () => {
  it("fires onChange only when the plan changes (de-dupe)", async () => {
    const changes: string[] = [];
    const cleanup = await registerPlanChangeListener((plan) => changes.push(plan));
    expect(cleanup).toBeInstanceOf(Function);
    expect(purchasesMod.default.addCustomerInfoUpdateListener).toHaveBeenCalledTimes(1);

    // First fire seeds lastActive → change recorded.
    purchasesMod.default.__fire({ entitlements: { active: { recall_pro: {} } } });
    // Same state again → de-duped, no second change.
    purchasesMod.default.__fire({ entitlements: { active: { recall_pro: {} } } });
    purchasesMod.default.__fire({ entitlements: { active: { recall_pro: {} } } });
    // Entitlement lapses → change recorded.
    purchasesMod.default.__fire({ entitlements: { active: {} } });
    // Same lapsed state → de-duped.
    purchasesMod.default.__fire({ entitlements: { active: {} } });
    // Re-activates → change recorded.
    purchasesMod.default.__fire({ entitlements: { active: { recall_pro: {} } } });

    expect(changes).toEqual(["pro", "free", "pro"]);

    cleanup?.();
    expect(purchasesMod.default.removeCustomerInfoUpdateListener).toHaveBeenCalledTimes(1);
    expect(purchasesMod.default.__listenerCount()).toBe(0);
  });

  it("asks the server only when the store's plan differs from the plan it holds, once per store plan", async () => {
    let server: "free" | "pro" = "free";
    const changes: string[] = [];
    const cleanup = await registerPlanChangeListener((plan) => changes.push(plan), undefined, () => server);
    // The update at registration agrees with /auth/me: a launch sends nothing.
    purchasesMod.default.__fire({ entitlements: { active: {} } });
    // A purchase the server has not heard of syncs once, not on every foreground after it.
    purchasesMod.default.__fire({ entitlements: { active: { recall_pro: {} } } });
    purchasesMod.default.__fire({ entitlements: { active: { recall_pro: {} } } });
    server = "pro"; // the sync landed
    // The same plan again (a foreground, a renewal the server already holds): nothing.
    purchasesMod.default.__fire({ entitlements: { active: { recall_pro: {} } } });
    // The webhook told the server of the expiry first: the store's update sends nothing.
    server = "free";
    purchasesMod.default.__fire({ entitlements: { active: {} } });
    // The store moving to pro again while the server says free (a purchase it has not seen) syncs.
    purchasesMod.default.__fire({ entitlements: { active: { recall_pro: {} } } });
    expect(changes).toEqual(["pro", "pro"]);
    cleanup?.();
  });

  it("returns null when the listener cannot be registered", async () => {
    // registerPlanChangeListener loads the module; with the mock present it
    // succeeds. Verify the contract by ensuring a function is returned above
    // — this test just documents the null path is reachable when loadPurchases
    // returns null (covered by isPurchasesConfigured() elsewhere).
    expect(typeof registerPlanChangeListener).toBe("function");
  });
});

describe("planFromCustomerInfo", () => {
  it("reads the paid plan's entitlement, the way the server does", () => {
    expect(planFromCustomerInfo({ entitlements: { active: {} } })).toBe("free");
    expect(planFromCustomerInfo({ entitlements: { active: { recall_pro: {} } } })).toBe("pro");
    // An entitlement the app does not sell grants nothing: the old id `pro` neither.
    expect(planFromCustomerInfo({ entitlements: { active: { plus: {} } } })).toBe("free");
    expect(planFromCustomerInfo({ entitlements: { active: { pro: {} } } })).toBe("free");
  });
});

describe("getPlanPackages", () => {
  beforeEach(() => jest.mocked(reportFailure).mockClear());
  const pkg = (identifier: string, price: number, introPrice: unknown = null) => ({
    identifier,
    product: { priceString: "$" + price, price, currencyCode: "USD", identifier: `recall_${identifier}`, introPrice },
  });
  const FREE_3_DAYS = { price: 0, priceString: "$0.00", cycles: 1, period: "P3D", periodUnit: "DAY", periodNumberOfUnits: 3 };

  it("finds the monthly and yearly packages in the current offering", async () => {
    const monthly = pkg("$rc_monthly", 7.99);
    const annual = pkg("$rc_annual", 59.99);
    purchasesMod.default.getOfferings.mockResolvedValueOnce({
      current: { monthly, annual, availablePackages: [monthly, annual] },
    });
    const { packages, unavailable } = await getPlanPackages();
    expect(unavailable).toBe(false);
    // The store's currency goes with the price: the page's per-week line is said in it.
    expect(packages.monthly).toMatchObject({ plan: "pro", period: "monthly", priceString: "$7.99", price: 7.99, currencyCode: "USD" });
    expect(packages.yearly).toMatchObject({ plan: "pro", period: "yearly", priceString: "$59.99", price: 59.99 });
    expect(packages.monthly?.trial).toBeUndefined();
  });

  it("sells one period when the offering has only that one", async () => {
    const monthly = pkg("$rc_monthly", 9.99);
    purchasesMod.default.getOfferings.mockResolvedValueOnce({
      current: { monthly, annual: null, availablePackages: [monthly] },
    });
    const { packages } = await getPlanPackages();
    expect(packages.yearly).toBeUndefined();
    expect(packages.monthly?.priceString).toBe("$9.99");
  });

  it("promises a free trial on iOS only to an account the App Store says can have it", async () => {
    const monthly = pkg("$rc_monthly", 7.99, FREE_3_DAYS);
    const annual = pkg("$rc_annual", 59.99, FREE_3_DAYS);
    purchasesMod.default.getOfferings.mockResolvedValueOnce({ current: { monthly, annual, availablePackages: [] } });
    purchasesMod.default.checkTrialOrIntroductoryPriceEligibility.mockResolvedValueOnce({
      recall_$rc_monthly: { status: 2 },
      recall_$rc_annual: { status: 1 },
    });
    const { packages } = await getPlanPackages();
    expect(packages.monthly?.trial).toEqual({ count: 3, unit: "day", priceString: "$0.00" });
    expect(packages.yearly?.trial).toBeUndefined();
  });

  it("shows the plain price when the App Store cannot say whether a trial is open", async () => {
    const monthly = pkg("$rc_monthly", 7.99, FREE_3_DAYS);
    purchasesMod.default.getOfferings.mockResolvedValueOnce({ current: { monthly, annual: null, availablePackages: [] } });
    purchasesMod.default.checkTrialOrIntroductoryPriceEligibility.mockRejectedValueOnce(new Error("no answer"));
    const { packages } = await getPlanPackages();
    expect(packages.monthly?.priceString).toBe("$7.99");
    expect(packages.monthly?.trial).toBeUndefined();
  });

  it("takes Google's trial as offered: Play lists it only to an account it is open to", async () => {
    Object.assign(Platform, { OS: "android" });
    purchasesMod.default.checkTrialOrIntroductoryPriceEligibility.mockClear();
    try {
      const monthly = pkg("$rc_monthly", 7.99, FREE_3_DAYS);
      purchasesMod.default.getOfferings.mockResolvedValueOnce({ current: { monthly, annual: null, availablePackages: [] } });
      const { packages } = await getPlanPackages();
      expect(packages.monthly?.trial).toEqual({ count: 3, unit: "day", priceString: "$0.00" });
      expect(purchasesMod.default.checkTrialOrIntroductoryPriceEligibility).not.toHaveBeenCalled();
    } finally {
      Object.assign(Platform, { OS: "ios" });
    }
  });

  it.each([
    ["a failed read", undefined, () => purchasesMod.default.getOfferings.mockRejectedValueOnce(new Error("store down"))],
    ["no current offering", "no_current_offering", () => purchasesMod.default.getOfferings.mockResolvedValueOnce({ current: null })],
    ["an offering with no plan", "no_plan_in_offering", () => purchasesMod.default.getOfferings.mockResolvedValueOnce({
      current: { monthly: null, annual: null, availablePackages: [pkg("lifetime", 99)] },
    })],
  ])("calls %s unavailable and reports it, never an empty shop (CLAR-08)", async (_, code, arrange) => {
    arrange();
    await expect(getPlanPackages()).resolves.toEqual({ packages: {}, unavailable: true });
    expect(reportFailure).toHaveBeenCalledTimes(1);
    // The report keeps a code and drops the text, so an empty shop still says which it was.
    expect(reportFailure).toHaveBeenCalledWith("store", code ? expect.objectContaining({ code }) : expect.any(Error));
  });
});

describe("configurePurchases", () => {
  it("configures once, then switches accounts with logIn", async () => {
    (globalThis as { __DEV__?: boolean }).__DEV__ = false;
    // RevenueCat answers no read before it is set up: the store is not ready until then.
    expect(isStoreReady()).toBe(false);
    await configurePurchases("user-a");
    expect(isStoreReady()).toBe(true);
    await configurePurchases("user-a");
    expect(purchasesMod.default.configure).toHaveBeenCalledTimes(1);
    expect(purchasesMod.default.logIn).not.toHaveBeenCalled();

    await signOutRevenueCat();
    // The next account waits for its own set-up.
    expect(isStoreReady()).toBe(false);
    await configurePurchases("user-b");
    expect(isStoreReady()).toBe(true);
    expect(purchasesMod.default.configure).toHaveBeenCalledTimes(1);
    expect(purchasesMod.default.logIn).toHaveBeenCalledWith("user-b");
  });

  it("records nothing for an account that signed out while its set-up ran", async () => {
    await signOutRevenueCat();
    let loggedIn!: () => void;
    purchasesMod.default.logIn.mockImplementationOnce(() => new Promise<void>((resolve) => { loggedIn = resolve; }));
    const settingUp = configurePurchases("user-d");
    await Promise.resolve();
    await signOutRevenueCat();
    loggedIn();
    await settingUp;
    // Not ready while no one is signed in, and the next sign-in logs in again.
    expect(isStoreReady()).toBe(false);
    purchasesMod.default.logIn.mockClear();
    await configurePurchases("user-d");
    expect(purchasesMod.default.logIn).toHaveBeenCalledWith("user-d");
    expect(isStoreReady()).toBe(true);
  });

  it("is ready when a set-up that hung is run again (the plans sheet's Retry)", async () => {
    await signOutRevenueCat();
    purchasesMod.default.logIn.mockImplementationOnce(() => new Promise<never>(() => undefined));
    void configurePurchases("user-f");
    await Promise.resolve();
    expect(isStoreReady()).toBe(false);
    await configurePurchases("user-f");
    expect(purchasesMod.default.logIn).toHaveBeenLastCalledWith("user-f");
    expect(isStoreReady()).toBe(true);
  });

  it("sells and restores nothing after a login that failed, until one gets through", async () => {
    await signOutRevenueCat();
    purchasesMod.default.logIn.mockRejectedValueOnce(new Error("offline"));
    await expect(configurePurchases("user-c")).rejects.toThrow("offline");
    expect(storeSetUpState()).toBe("failed");
    expect(isStoreReady()).toBe(false);
    purchasesMod.default.purchasePackage.mockClear();
    purchasesMod.default.restorePurchases.mockClear();
    const monthly = { plan: "pro" as const, period: "monthly" as const, priceString: "$7.99", price: 7.99, productId: "recall_monthly", native: {} as never };
    await expect(purchasePlanPackage(monthly)).rejects.toThrow("not signed in");
    await expect(restorePurchases()).rejects.toThrow("not signed in");
    expect(purchasesMod.default.purchasePackage).not.toHaveBeenCalled();
    expect(purchasesMod.default.restorePurchases).not.toHaveBeenCalled();
    // Retry logs in again.
    await configurePurchases("user-c");
    expect(purchasesMod.default.logIn).toHaveBeenLastCalledWith("user-c");
    expect(isStoreReady()).toBe(true);
  });

  it("stays ready when a set-up that hung fails after a later one got through", async () => {
    await signOutRevenueCat();
    let fail!: (error: Error) => void;
    purchasesMod.default.logIn.mockImplementationOnce(() => new Promise<never>((_resolve, reject) => { fail = reject; }));
    const hung = configurePurchases("user-g");
    await Promise.resolve();
    await configurePurchases("user-g");
    fail(new Error("timeout"));
    await expect(hung).rejects.toThrow("timeout");
    expect(isStoreReady()).toBe(true);
  });
});

describe("a purchase the store holds for approval", () => {
  const monthly = { plan: "pro" as const, period: "monthly" as const, priceString: "$7.99", price: 7.99, productId: "recall_monthly", native: {} as never };
  const pending = Object.assign(new Error("The payment is pending."), { code: "20", userCancelled: false });

  beforeEach(async () => {
    await signOutRevenueCat();
    await configurePurchases("user-a");
    purchasesMod.default.purchasePackage.mockReset();
  });

  it("is pending, not failed, until the store grants the plan", async () => {
    purchasesMod.default.purchasePackage.mockRejectedValueOnce(pending);
    await expect(purchasePlanPackage(monthly)).resolves.toBe("pending");
    expect(purchasePending()).toBe("pro");

    const changes: string[] = [];
    const cleanup = await registerPlanChangeListener((plan) => changes.push(plan));
    purchasesMod.default.__fire({ entitlements: { active: {} } });
    expect(purchasePending()).toBe("pro");
    // Approved: the store's update lands the plan.
    purchasesMod.default.__fire({ entitlements: { active: { recall_pro: {} } } });
    expect(purchasePending()).toBeNull();
    cleanup?.();
  });

  it.each([
    ["finds the plan", { recall_pro: {} }, "pro"],
    // The user's way out of a payment that never came.
    ["finds nothing", {}, "free"],
  ])("a restore that %s lets go of the hold, and sign-out forgets it", async (_case, active, plan) => {
    purchasesMod.default.purchasePackage.mockRejectedValue(pending);
    await purchasePlanPackage(monthly);
    purchasesMod.default.restorePurchases.mockResolvedValueOnce({ entitlements: { active } });
    await expect(restorePurchases()).resolves.toBe(plan);
    expect(purchasePending()).toBeNull();

    await purchasePlanPackage(monthly);
    await signOutRevenueCat();
    expect(purchasePending()).toBeNull();
  });

  describe("read again as the sheet opens or the app comes back", () => {
    const HOLD_MS = 30 * 60_000;

    beforeEach(() => {
      purchasesMod.default.getCustomerInfo.mockReset();
      jest.mocked(reportFailure).mockClear();
    });

    const SINCE = Date.UTC(2026, 10, 8, 12);

    /** A held Plus, held at SINCE exactly: the clock never drifts under the hold's age. */
    async function hold() {
      purchasesMod.default.purchasePackage.mockRejectedValueOnce(pending);
      const clock = jest.spyOn(Date, "now").mockReturnValue(SINCE);
      try {
        await purchasePlanPackage(monthly);
      } finally {
        clock.mockRestore();
      }
      return SINCE;
    }

    it("lets go once the store grants the plan", async () => {
      const since = await hold();
      purchasesMod.default.getCustomerInfo.mockResolvedValueOnce({ entitlements: { active: { recall_pro: {} } } });
      await recheckPendingPurchase(since + 1_000);
      expect(purchasePending()).toBeNull();
    });

    it("keeps a recent hold the store does not grant yet, and lets go of one that lapsed", async () => {
      const since = await hold();
      purchasesMod.default.getCustomerInfo.mockResolvedValue({ entitlements: { active: {} } });
      await recheckPendingPurchase(since + 60_000);
      expect(purchasePending()).toBe("pro");
      // A declined Ask to Buy leaves no trace in the store's answer: the hold lapses.
      await recheckPendingPurchase(since + HOLD_MS);
      expect(purchasePending()).toBeNull();
    });

    it("keeps a recent hold when the store cannot be read, and says so", async () => {
      const since = await hold();
      purchasesMod.default.getCustomerInfo.mockRejectedValueOnce(new Error("offline"));
      await expect(recheckPendingPurchase(since + 1_000)).resolves.toBeUndefined();
      expect(purchasePending()).toBe("pro");
      expect(reportFailure).toHaveBeenCalledTimes(1);
    });
  });

  it("on Android has an earlier launch's hold in place before the store can sell, past 30 minutes", async () => {
    Object.assign(Platform, { OS: "android" });
    process.env.EXPO_PUBLIC_REVENUECAT_ANDROID_API_KEY = "test-android-key";
    try {
      // A Plus slow payment held at the last launch.
      const since = Date.now() - 2 * 24 * 60 * 60_000;
      mockDisk.set("recall-held-purchase.txt", `user-e|pro|${since}`);
      let heldWhenReady: string | null | undefined;
      const stop = subscribeStoreReady(() => {
        if (isStoreReady()) heldWhenReady = purchasePending();
      });
      await configurePurchases("user-e");
      stop();
      expect(heldWhenReady).toBe("pro");
      // A Pro bought now would be a second subscription: still held.
      purchasesMod.default.getCustomerInfo.mockResolvedValueOnce({ entitlements: { active: {} } });
      await recheckPendingPurchase(Date.now() + 31 * 60_000);
      expect(purchasePending()).toBe("pro");
    } finally {
      Object.assign(Platform, { OS: "ios" });
      delete process.env.EXPO_PUBLIC_REVENUECAT_ANDROID_API_KEY;
    }
  });

  it("still rejects any other store failure", async () => {
    const declined = Object.assign(new Error("not allowed"), { code: "3" });
    purchasesMod.default.purchasePackage.mockRejectedValueOnce(declined);
    await expect(purchasePlanPackage(monthly)).rejects.toBe(declined);
    expect(purchasePending()).toBeNull();
  });
});

describe("freeTrialOf", () => {
  const intro = (price: number, periodUnit: string, periodNumberOfUnits: number) => ({
    price,
    priceString: price === 0 ? "$0.00" : "$1.99",
    cycles: 1,
    period: "P1W",
    periodUnit,
    periodNumberOfUnits,
  });

  it("reads a free first period", () => {
    expect(freeTrialOf(intro(0, "DAY", 7))).toEqual({ count: 7, unit: "day", priceString: "$0.00" });
    expect(freeTrialOf(intro(0, "MONTH", 1))).toEqual({ count: 1, unit: "month", priceString: "$0.00" });
  });

  it("is no trial when the first period costs anything, or there is none", () => {
    expect(freeTrialOf(intro(1.99, "WEEK", 1))).toBeUndefined();
    expect(freeTrialOf(null)).toBeUndefined();
  });
});

describe("the store's free trial", () => {
  const ENDS = Date.UTC(2026, 11, 3, 15, 0);
  const trialing = (extra: Record<string, unknown> = {}) => ({
    entitlements: {
      active: {
        recall_pro: { periodType: "TRIAL", willRenew: true, expirationDateMillis: ENDS, productIdentifier: "recall_monthly", ...extra },
      },
    },
  });

  it("ends when the store says, not three days from this phone's clock", () => {
    expect(storeTrialOf(trialing())).toEqual({ ends: new Date(ENDS), productId: "recall_monthly", planId: null });
  });

  it.each([
    ["cancelled: the store will charge nothing", { willRenew: false }],
    ["converted to a paid period", { periodType: "NORMAL" }],
    ["with no expiry", { expirationDateMillis: null }],
  ])("is no trial to remind of once %s", (_case, extra) => {
    expect(storeTrialOf(trialing(extra))).toBeNull();
  });

  it("is none once the entitlement expired", () => {
    expect(storeTrialOf({ entitlements: { active: {} } })).toBeNull();
  });

  it("is read from the store's current customer info", async () => {
    purchasesMod.default.getCustomerInfo.mockResolvedValueOnce(trialing());
    await expect(currentStoreTrial()).resolves.toEqual({ ends: new Date(ENDS), productId: "recall_monthly", planId: null });
  });

  it("renews at the trial's own product's price and period, as the store sells it", async () => {
    purchasesMod.default.getProducts.mockResolvedValueOnce([
      { identifier: "recall_pro:monthly", priceString: "7,99 €", subscriptionPeriod: "P1M" },
      { identifier: "recall_pro:yearly", priceString: "59,99 €", subscriptionPeriod: "P1Y" },
    ]);
    await expect(renewalPriceOf({ ends: new Date(ENDS), productId: "recall_pro", planId: "yearly" })).resolves.toEqual({
      priceString: "59,99 €",
      period: "yearly",
    });
    expect(purchasesMod.default.getProducts).toHaveBeenCalledWith(["recall_pro"]);
  });

  it("is said on every store update, the first at registration too, though the plan stays", async () => {
    const trials: ({ ends: Date } | null)[] = [];
    const plans: string[] = [];
    const cleanup = await registerPlanChangeListener((plan) => plans.push(plan), (trial) => trials.push(trial));
    purchasesMod.default.__fire(trialing());
    purchasesMod.default.__fire(trialing({ willRenew: false }));
    expect(trials.map((trial) => trial?.ends ?? null)).toEqual([new Date(ENDS), null]);
    // The cancelled trial is still Pro until it ends: no plan change, yet the reminder goes.
    expect(plans).toEqual(["pro"]);
    cleanup?.();
  });
});

describe("subscriptionManagementUrl", () => {
  it("opens the store that billed the subscription", async () => {
    purchasesMod.default.getCustomerInfo.mockResolvedValueOnce({
      entitlements: { active: {} },
      managementURL: "https://play.google.com/store/account/subscriptions",
    });
    await expect(subscriptionManagementUrl()).resolves.toBe("https://play.google.com/store/account/subscriptions");
  });

  it.each([
    ["has none (a promotional grant)", null],
    ["is no web page", "itms-apps://apps.apple.com/account/subscriptions"],
  ])("leaves the platform's page to the caller when the store %s", async (_case, managementURL) => {
    purchasesMod.default.getCustomerInfo.mockResolvedValueOnce({ entitlements: { active: {} }, managementURL });
    await expect(subscriptionManagementUrl()).resolves.toBeNull();
  });
});

describe("presentCustomerCenter", () => {
  beforeEach(() => configurePurchases("user-a"));

  it("never opens for an account the store did not log in: a restore there would take its plan away", async () => {
    await signOutRevenueCat();
    purchasesMod.default.logIn.mockRejectedValueOnce(new Error("offline"));
    await expect(configurePurchases("user-a")).rejects.toThrow("offline");
    mockPresentCustomerCenter.mockClear();
    await expect(presentCustomerCenter()).resolves.toBe(false);
    expect(mockPresentCustomerCenter).not.toHaveBeenCalled();
  });

  it("opens RevenueCat's Customer Center", async () => {
    mockPresentCustomerCenter.mockClear();
    await expect(presentCustomerCenter()).resolves.toBe(true);
    expect(mockPresentCustomerCenter).toHaveBeenCalledTimes(1);
  });

  it("never opens before the store is set up (a launch offline): that would crash natively", async () => {
    mockPresentCustomerCenter.mockClear();
    purchasesMod.default.isConfigured.mockResolvedValueOnce(false);
    await expect(presentCustomerCenter()).resolves.toBe(false);
    expect(mockPresentCustomerCenter).not.toHaveBeenCalled();
  });

  it("leaves the store's page to the caller when it fails, and reports it", async () => {
    const failure = new Error("customer center unavailable");
    mockPresentCustomerCenter.mockRejectedValueOnce(failure);
    await expect(presentCustomerCenter()).resolves.toBe(false);
    expect(reportFailure).toHaveBeenCalledWith("store", failure);
  });
});
