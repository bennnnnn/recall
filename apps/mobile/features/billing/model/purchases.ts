import { Platform } from "react-native";

import type { PurchasesPackage } from "react-native-purchases";

import {
  expireHeldPurchase,
  heldPurchase,
  holdPurchase,
  forgetHeldPurchase,
  loadHeldPurchase,
  releaseHeldPurchase,
  settleHeldPurchase,
} from "@/features/billing/model/heldPurchase";
import { isExpoGo } from "@/lib/expoRuntime";
import { createValueStore } from "@/lib/listenerSet";
import type { PaidPlanId, PlanId } from "@/lib/plan";
import { reportFailure } from "@/lib/sentry";

/** The one paid plan's RevenueCat entitlement; the server maps the same id. */
const PRO_ENTITLEMENT_ID = "recall_pro";

/** How often the plan is paid for: the offering's standard monthly and annual packages. */
export type BillingPeriod = "monthly" | "yearly";
export const BILLING_PERIODS: readonly BillingPeriod[] = ["monthly", "yearly"];

/** Opaque handle — keeps react-native-purchases out of the static import graph
 * (its types are erased at build time). */
export type PlanPackage = {
  plan: PaidPlanId;
  period: BillingPeriod;
  /** Localized by the store ("$9.99", "9,99 €"); never hardcoded. */
  priceString: string;
  /** The same price as a number, in the store's currency: only to compare the periods. */
  price: number;
  /** The store's ISO 4217 currency ("USD"): the page's per-week price is said in it. */
  currencyCode?: string | null;
  productId: string;
  native: PurchasesPackage;
  /** A free first period the store gives this account; none when it gives none. */
  trial?: FreeTrial;
};

/** A free first period: "7 days", "1 month". `priceString` is the store's zero ("$0.00"). */
export type FreeTrial = { count: number; unit: "day" | "week" | "month" | "year"; priceString: string };

type IntroPrice = PurchasesPackage["product"]["introPrice"];
const TRIAL_UNITS = { DAY: "day", WEEK: "week", MONTH: "month", YEAR: "year" } as const;

/** The store's introductory price as a free trial, or none when it costs anything. */
export function freeTrialOf(intro: IntroPrice): FreeTrial | undefined {
  if (!intro || intro.price !== 0) return undefined;
  const unit = TRIAL_UNITS[intro.periodUnit as keyof typeof TRIAL_UNITS];
  const count = intro.periodNumberOfUnits * Math.max(1, intro.cycles);
  if (!unit || !(count > 0)) return undefined;
  return { count, unit, priceString: intro.priceString };
}

type ActiveEntitlements = Record<string, unknown>;
type CustomerInfoLike = { entitlements: { active: ActiveEntitlements }; managementURL?: string | null };
/** The fields of RevenueCat's `PurchasesEntitlementInfo` a trial is read from. */
type EntitlementLike = {
  periodType?: string;
  willRenew?: boolean;
  expirationDateMillis?: number | null;
  productIdentifier?: string;
  productPlanIdentifier?: string | null;
};

/** A free trial the store holds for this account: its end is the store's expiry. */
export type StoreTrialEnd = { ends: Date; productId: string; planId: string | null };

/** The account's trial while it will renew into a paid period: null for none, one the user
 * cancelled (the store then charges nothing), or a paid period. */
export function storeTrialOf(info: CustomerInfoLike): StoreTrialEnd | null {
  const entitlement = info.entitlements.active[PRO_ENTITLEMENT_ID] as EntitlementLike | undefined;
  if (!entitlement || entitlement.periodType !== "TRIAL" || entitlement.willRenew !== true) return null;
  const ends = entitlement.expirationDateMillis;
  if (typeof ends !== "number" || !entitlement.productIdentifier) return null;
  return { ends: new Date(ends), productId: entitlement.productIdentifier, planId: entitlement.productPlanIdentifier ?? null };
}

/** The price a trial renews at, from the store's own product: its localized price and period. */
export type RenewalPrice = { priceString: string; period: BillingPeriod };

type PurchasesModule = typeof import("react-native-purchases");

let purchasesModule: PurchasesModule | null | undefined;

function revenueCatApiKey(): string | null {
  if (Platform.OS === "ios") {
    const key = process.env.EXPO_PUBLIC_REVENUECAT_IOS_API_KEY?.trim();
    return key || null;
  }
  if (Platform.OS === "android") {
    const key = process.env.EXPO_PUBLIC_REVENUECAT_ANDROID_API_KEY?.trim();
    return key || null;
  }
  return null;
}

export function isPurchasesConfigured(): boolean {
  if (isExpoGo()) return false;
  return revenueCatApiKey() != null;
}

export function isPurchaseCancelled(error: unknown): boolean {
  return Boolean(
    error &&
      typeof error === "object" &&
      "userCancelled" in error &&
      error.userCancelled === true,
  );
}

/** The plan the store says is active (what the server will also find). */
export function planFromCustomerInfo(info: CustomerInfoLike): PlanId {
  return info.entitlements.active[PRO_ENTITLEMENT_ID] != null ? "pro" : "free";
}

async function loadPurchases(): Promise<PurchasesModule | null> {
  if (purchasesModule !== undefined) return purchasesModule;
  if (!isPurchasesConfigured()) {
    purchasesModule = null;
    return null;
  }
  try {
    purchasesModule = await import("react-native-purchases");
    return purchasesModule;
  } catch (error) {
    // A configured build without the store's native module: no plan can be bought.
    reportFailure("store", error);
    purchasesModule = null;
    return null;
  }
}

/** App user id RevenueCat is set up for in this process (configure runs once). */
let configuredAppUserId: string | null = null;

/**
 * RevenueCat answers no read before it is set up for the signed-in account, and that waits
 * for the server to confirm the account: a read before then came back "store unavailable".
 * Ready only once the store holds that account: a purchase made after a login that failed
 * went to nobody, and the buyer stayed on Free.
 */
type StoreSetUp = "waiting" | "ready" | "failed";
const storeSetUp = createValueStore<StoreSetUp>("waiting");

/** Raised by each sign-out: a set-up still running for the account that left records nothing. */
let setupGeneration = 0;

export const subscribeStoreReady = storeSetUp.subscribe;

/** The store can be read now: set up for this account, or not in this build at all. */
export function isStoreReady(): boolean {
  return storeSetUpState() === "ready";
}

export function storeSetUpState(): StoreSetUp {
  return isPurchasesConfigured() ? storeSetUp.get() : "ready";
}

/** Nothing is bought or restored for an account the store does not hold. */
function requireStoreAccount(): void {
  if (!isStoreReady()) throw new Error("The store is not signed in to this account");
}

export async function configurePurchases(appUserId: string): Promise<void> {
  const generation = setupGeneration;
  const current = () => generation === setupGeneration;
  const mod = await loadPurchases();
  const apiKey = revenueCatApiKey();
  if (!mod || !apiKey) {
    // Nothing to set up: each read reports the store unavailable.
    if (current()) storeSetUp.set("ready");
    return;
  }
  if (configuredAppUserId === appUserId) return;
  storeSetUp.set("waiting");
  try {
    if (configuredAppUserId == null) {
      mod.default.setLogLevel(__DEV__ ? mod.LOG_LEVEL.DEBUG : mod.LOG_LEVEL.WARN);
      await mod.default.configure({ apiKey, appUserID: appUserId });
    } else {
      // A second configure is unsupported; switching accounts is a logIn.
      await mod.default.logIn(appUserId);
    }
    // Signed out meanwhile: the store was logged out, so the next sign-in logs in again.
    configuredAppUserId = current() ? appUserId : "";
  } catch (error) {
    // Unless a set-up run again meanwhile (Retry) got through.
    if (current() && configuredAppUserId !== appUserId) storeSetUp.set("failed");
    throw error;
  }
  if (!current()) return;
  // An Android hold from an earlier launch is in place before anything can be bought.
  await loadHeldPurchase(appUserId);
  if (current()) storeSetUp.set("ready");
}

/**
 * Reads the store again for a held purchase (`heldPurchase.ts`), as the sheet opens and as
 * the app comes back: one the store now grants is done, and one past its time lets go.
 * Never rejects.
 */
export async function recheckPendingPurchase(now: number = Date.now()): Promise<void> {
  if (!heldPurchase()) return;
  const mod = await loadPurchases();
  if (!mod) return;
  try {
    settleHeldPurchase(planFromCustomerInfo(await mod.default.getCustomerInfo()));
  } catch (error) {
    reportFailure("store", error);
  }
  expireHeldPurchase(now);
}

export type PlanOffer = {
  packages: Partial<Record<BillingPeriod, PlanPackage>>;
  /** The store could not be read, or sells no plan: say so and offer a retry. */
  unavailable: boolean;
};

const STORE_UNAVAILABLE: PlanOffer = { packages: {}, unavailable: true };

/** A store that answered and sells nothing. The report drops an error's text; its code says which. */
function storeSellsNothing(code: "no_current_offering" | "no_plan_in_offering"): Error {
  return Object.assign(new Error(`The store sells no plan: ${code}`), { code });
}

/**
 * The store's packages for the paid plan in the current offering, by billing period. A failed read
 * is `unavailable`, never an empty offer that looks like "no products".
 */
export async function getPlanPackages(): Promise<PlanOffer> {
  const mod = await loadPurchases();
  if (!mod) return STORE_UNAVAILABLE;
  let offerings: Awaited<ReturnType<PurchasesModule["default"]["getOfferings"]>>;
  try {
    offerings = await mod.default.getOfferings();
  } catch (error) {
    reportFailure("store", error);
    return STORE_UNAVAILABLE;
  }
  const offering = offerings.current;
  if (!offering) {
    reportFailure("store", storeSellsNothing("no_current_offering"));
    return STORE_UNAVAILABLE;
  }
  const found: Partial<Record<BillingPeriod, PlanPackage>> = {};
  const periods: [BillingPeriod, PurchasesPackage | null][] = [
    ["monthly", offering.monthly],
    ["yearly", offering.annual],
  ];
  for (const [period, pkg] of periods) {
    if (!pkg) continue;
    found[period] = {
      plan: "pro",
      period,
      priceString: pkg.product.priceString,
      price: pkg.product.price,
      currencyCode: pkg.product.currencyCode,
      productId: pkg.product.identifier,
      native: pkg,
    };
  }
  if (!found.monthly && !found.yearly) {
    reportFailure("store", storeSellsNothing("no_plan_in_offering"));
    return STORE_UNAVAILABLE;
  }
  await addFreeTrials(mod, Object.values(found));
  return { packages: found, unavailable: false };
}

/**
 * A free trial is promised only to an account that gets it. Google lists a trial offer only
 * to an account it is open to; the App Store lists it to everyone, so iOS asks the store, and
 * an answer other than eligible (or no answer) shows the plain price.
 */
async function addFreeTrials(mod: PurchasesModule, packages: PlanPackage[]): Promise<void> {
  const offered = packages.filter((pkg) => freeTrialOf(pkg.native.product.introPrice));
  if (offered.length === 0) return;
  let eligible = (_productId: string) => true;
  if (Platform.OS === "ios") {
    try {
      const status = await mod.default.checkTrialOrIntroductoryPriceEligibility(
        offered.map((pkg) => pkg.productId),
      );
      const yes = mod.default.INTRO_ELIGIBILITY_STATUS.INTRO_ELIGIBILITY_STATUS_ELIGIBLE;
      eligible = (productId) => status[productId]?.status === yes;
    } catch (error) {
      reportFailure("store", error);
      return;
    }
  }
  for (const pkg of offered) {
    if (eligible(pkg.productId)) pkg.trial = freeTrialOf(pkg.native.product.introPrice);
  }
}

/** RevenueCat rejects a purchase the store holds for approval with this code, on both stores. */
function isPaymentPending(mod: PurchasesModule, error: unknown): boolean {
  const code = (error as { code?: unknown } | null)?.code;
  return code === mod.PURCHASES_ERROR_CODE.PAYMENT_PENDING_ERROR;
}

/**
 * Buy the plan for a period; resolves with the plan the store now reports, or "pending" when
 * the store holds the purchase for approval (`heldPurchase.ts`). A subscriber changes period
 * in the store's own subscription page, so nothing here replaces a subscription.
 */
export async function purchasePlanPackage(pkg: PlanPackage): Promise<PlanId | "pending"> {
  const mod = await loadPurchases();
  if (!mod) return "free";
  requireStoreAccount();
  let result: Awaited<ReturnType<PurchasesModule["default"]["purchasePackage"]>>;
  try {
    result = await mod.default.purchasePackage(pkg.native);
  } catch (error) {
    if (!isPaymentPending(mod, error)) throw error;
    holdPurchase(configuredAppUserId ?? "", pkg.plan);
    return "pending";
  }
  const plan = planFromCustomerInfo(result.customerInfo);
  settleHeldPurchase(plan);
  return plan;
}

/** The trial the store holds for this account now (`storeTrialOf`); null for none or no store. */
export async function currentStoreTrial(): Promise<StoreTrialEnd | null> {
  const mod = await loadPurchases();
  if (!mod) return null;
  try {
    return storeTrialOf(await mod.default.getCustomerInfo());
  } catch (error) {
    reportFailure("store", error);
    return null;
  }
}

/** What the trial's product renews at, as the store sells it; null when it cannot say. A Play
 * subscription lists one product per base plan: the trial's own plan is the one. */
export async function renewalPriceOf(trial: StoreTrialEnd): Promise<RenewalPrice | null> {
  const mod = await loadPurchases();
  if (!mod) return null;
  try {
    const products = await mod.default.getProducts([trial.productId]);
    const own = trial.planId ? `${trial.productId}:${trial.planId}` : trial.productId;
    const product = products.find((item) => item.identifier === own) ?? products[0];
    if (!product) return null;
    return { priceString: product.priceString, period: product.subscriptionPeriod === "P1Y" ? "yearly" : "monthly" };
  } catch (error) {
    reportFailure("store", error);
    return null;
  }
}

/**
 * Where the subscription is managed: RevenueCat's `managementURL`, the page of the store that
 * billed it (a subscription bought on Android, opened on an iPhone, is managed in Google
 * Play). Null when the store has none (a promotional grant) or cannot be read.
 */
export async function subscriptionManagementUrl(): Promise<string | null> {
  const mod = await loadPurchases();
  if (!mod) return null;
  try {
    const url = (await mod.default.getCustomerInfo()).managementURL;
    return typeof url === "string" && url.startsWith("https://") ? url : null;
  } catch (error) {
    reportFailure("store", error);
    return null;
  }
}

/**
 * Opens RevenueCat's Customer Center over the app: the subscription's own page (cancel,
 * change period, restore, ask for a refund), set up in the RevenueCat dashboard. Resolves
 * false when it cannot open (no store in this build, as in Expo Go, RevenueCat UI missing,
 * or it failed): the caller opens the store's page instead (`subscriptionManagementUrl`).
 */
export async function presentCustomerCenter(): Promise<boolean> {
  const mod = await loadPurchases();
  if (!mod) return false;
  try {
    // RevenueCat UI does not check that the store is set up: before `configurePurchases` has
    // run (a launch offline), the native Customer Center would crash the app. The store page then.
    // Nor for an account the store does not hold: a restore there would take its plan away.
    if (!isStoreReady() || !(await mod.default.isConfigured())) return false;
    const { default: RevenueCatUI } = await import("react-native-purchases-ui");
    await RevenueCatUI.presentCustomerCenter();
    return true;
  } catch (error) {
    reportFailure("store", error);
    return false;
  }
}

/**
 * Restore store purchases; resolves with the plan they grant. A restore also lets go of a
 * held purchase: it is the user's way to check again after a payment that never came.
 */
export async function restorePurchases(): Promise<PlanId> {
  const mod = await loadPurchases();
  if (!mod) return "free";
  requireStoreAccount();
  const info = await mod.default.restorePurchases();
  await releaseHeldPurchase();
  return planFromCustomerInfo(info);
}

/**
 * L4: log out RevenueCat so the next user doesn't inherit the prior user's
 * entitlements / customer info. No-op when Purchases isn't configured.
 */
export async function signOutRevenueCat(): Promise<void> {
  // The next account waits for its own set-up, and sees no purchase this one has waiting for
  // approval (its file stays for it: `heldPurchase.ts`).
  setupGeneration += 1;
  storeSetUp.set("waiting");
  forgetHeldPurchase();
  const mod = await loadPurchases();
  if (!mod) return;
  try {
    await mod.default.logOut();
  } catch {
    // best-effort — local token clear is what matters
  }
  // logOut leaves an anonymous id; the next sign-in logs in by app user id.
  if (configuredAppUserId != null) configuredAppUserId = "";
}

/**
 * Register a listener that fires when the store's plan differs from the server's (free / pro).
 * RevenueCat calls customerInfoUpdateListener on purchase/restore/expiry, on app foreground and
 * once at registration with the current state. `onChange` runs only when the store's plan is
 * not the plan the server holds now (`serverPlan`, read at each update), and at most once per
 * store plan: a launch whose store agrees with `/auth/me` asks the server nothing, and a
 * disagreement is synced once, not on every foreground. A purchase, restore or expiry moves the
 * store's plan, so it still syncs when the server has not heard of it yet.
 *
 * Returns a cleanup that removes the listener, or null when Purchases isn't
 * available (Expo Go / web / no API key). */
export async function registerPlanChangeListener(
  onChange: (plan: PlanId) => void,
  onTrial?: (trial: StoreTrialEnd | null) => void,
  serverPlan?: () => PlanId | null | undefined,
): Promise<(() => void) | null> {
  const mod = await loadPurchases();
  if (!mod) return null;
  let lastPlan: PlanId | null = null;
  const listener = (info: CustomerInfoLike) => {
    // Every update, the first at registration too: the trial reminder is set again at a
    // launch, and a trial cancelled, converted or expired takes it away, though the plan did
    // not change (`trialReminder.followStoreTrial`).
    onTrial?.(storeTrialOf(info));
    const plan = planFromCustomerInfo(info);
    // An approved Ask to Buy or pending payment arrives here.
    settleHeldPurchase(plan);
    if (plan === lastPlan) return;
    lastPlan = plan;
    // The server already holds this plan: nothing to confirm.
    if (serverPlan?.() === plan) return;
    onChange(plan);
  };
  mod.default.addCustomerInfoUpdateListener(listener);
  return () => {
    mod.default.removeCustomerInfoUpdateListener(listener);
  };
}
