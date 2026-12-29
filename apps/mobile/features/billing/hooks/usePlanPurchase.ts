import { useCallback, useEffect, useState } from "react";

import { priceWithPeriod } from "@/features/billing/model/planCopy";
import {
  currentStoreTrial,
  isPurchaseCancelled,
  type PlanPackage,
  purchasePlanPackage,
  isStoreReady,
  restorePurchases,
} from "@/features/billing/model/purchases";
import { afterProWelcome, welcomeToPro } from "@/features/billing/model/proWelcome";
import { canRemindTrialEnd, remindBeforeTrialEnds } from "@/features/billing/model/trialReminder";
import type { Translate } from "@/lib/i18n/translate";
import { type PlanId, planOf } from "@/lib/plan";
import { trackProductEvent } from "@/lib/productAnalytics";
import { reportFailure } from "@/lib/sentry";

type Options = {
  token: string | null;
  /** The signed-in account and the plan the server holds for it: only a Free account is
   * welcomed to Pro, once (`proWelcome.ts`). */
  user: { id: string; plan?: string | null } | null;
  /** A purchase the store holds for approval: none other is started meanwhile. */
  pending: unknown;
  /** The page promised the trial reminder (notifications can arrive): only then is it set. */
  canRemind: boolean;
  /** The server reads the store again; resolves to the plan it now holds. */
  syncSubscription: () => Promise<PlanId | null>;
  onClose: () => void;
  t: Translate;
};

/** What the page says after a purchase: what went wrong, or that a paid plan is on its way. */
function usePurchaseNotes() {
  const [error, setError] = useState<string | null>(null);
  // The store took the payment and the server has not seen it yet: news, not a failure.
  const [syncPending, setSyncPending] = useState(false);

  const clearSaid = useCallback(() => {
    setError(null);
    setSyncPending(false);
  }, []);
  return { error, syncPending, setError, setSyncPending, clearSaid };
}

/**
 * Buying and restoring on the plans page: one at a time, what went wrong said in words, and
 * the server told to read the store once it took the payment. A trial bought here gets the
 * reminder the page promised, two days before the store says it ends.
 */
export function usePlanPurchase({ token, user, pending, canRemind, syncSubscription, onClose, t }: Options) {
  const account = user?.id ?? null;
  const current = planOf(user);
  const [busy, setBusy] = useState<"buy" | "restore" | null>(null);
  const { error, syncPending, setError, setSyncPending, clearSaid } = usePurchaseNotes();

  /** The server reads the store again. The store took the payment, so a failure here says
   * "pending", never that it failed: the plan listener and the webhook still land it. The
   * page closes only once the server holds the plan the store sold (`bought`); a server that
   * has not seen it yet (the store's webhook behind, a sandbox purchase) keeps the page open
   * on the same "pending" line, never a silent close onto a Free account. An account that was
   * Free when the user tapped is then welcomed to Pro, once (`proWelcome.ts`). */
  const syncAfterStore = async (bought: PlanId, before: PlanId) => {
    if (!token) return;
    try {
      const synced = await syncSubscription();
      if (synced === bought) {
        onClose();
        if (before === "free" && bought !== "free" && account) await welcomeToPro(account);
        return;
      }
      setSyncPending(true);
    } catch (error) {
      reportFailure("purchase_sync", error);
      setSyncPending(true);
    }
  };

  const subscribe = async (pkg: PlanPackage) => {
    if (!token || busy || pending) return;
    const plan = pkg.plan;
    setBusy("buy");
    clearSaid();
    const before = current;
    trackProductEvent("purchase_started", { plan });
    let purchased: PlanId | "pending" = "free";
    try {
      purchased = await purchasePlanPackage(pkg);
    } catch (purchaseError) {
      const cancelled = isPurchaseCancelled(purchaseError);
      trackProductEvent("purchase_failed", { plan, reason: cancelled ? "cancelled" : "error" });
      if (!cancelled) reportFailure("purchase", purchaseError);
      if (!cancelled) setError(t("upgrade.purchase_failed"));
      setBusy(null);
      return;
    }
    // Neither bought nor failed: the store waits for approval, and the plan listener lands it.
    if (purchased === "pending") {
      setBusy(null);
      return;
    }
    if (purchased !== plan) {
      trackProductEvent("purchase_failed", { plan, reason: "error" });
      setError(t("upgrade.purchase_failed"));
      setBusy(null);
      return;
    }
    trackProductEvent("purchase_succeeded", { plan });
    await syncAfterStore(plan, before);
    setBusy(null);
    // The page promised a reminder two days before the trial ends: set as the trial starts,
    // after the plan lands, so the notifications prompt it may show never holds the purchase
    // up, and after the thanks for going Pro has closed, so its ask never covers the thanks.
    // The end is the store's own expiry for this trial, never this phone's clock.
    if (pkg.trial && canRemind) {
      const price = priceWithPeriod(pkg, t);
      void afterProWelcome()
        .then(currentStoreTrial)
        .then((trial) => (trial ? remindBeforeTrialEnds(trial.ends, price) : false));
    }
  };

  const restore = async () => {
    if (!token || busy) return;
    clearSaid();
    if (!isStoreReady()) {
      setError(t("upgrade.store_unavailable"));
      return;
    }
    const before = current;
    setBusy("restore");
    try {
      const restored = await restorePurchases();
      if (restored === "free") {
        setError(t("upgrade.restore_empty"));
        return;
      }
      await syncAfterStore(restored, before);
    } catch (error) {
      reportFailure("purchase_restore", error);
      setError(t("upgrade.purchase_failed"));
    } finally {
      setBusy(null);
    }
  };

  return { busy, error, syncPending, clearSaid, subscribe, restore };
}

/** Whether the page may promise the trial reminder: read again each time it opens. */
export function useCanRemindTrialEnd(visible: boolean): boolean {
  const [canRemind, setCanRemind] = useState(false);
  useEffect(() => {
    if (!visible) return;
    let cancelled = false;
    void canRemindTrialEnd().then((can) => {
      if (!cancelled) setCanRemind(can);
    });
    return () => {
      cancelled = true;
    };
  }, [visible]);
  return canRemind;
}
