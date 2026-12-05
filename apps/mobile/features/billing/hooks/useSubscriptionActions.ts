import { useCallback } from "react";

import { useAuth } from "@/contexts/AuthContext";
import { configurePurchases } from "@/features/billing/model/purchases";
import { api } from "@/lib/api";
import { type PaidPlanId, type PlanId, planOf } from "@/lib/plan";
import { reportFailure } from "@/lib/sentry";

export function useSubscriptionActions() {
  const { token, user, refreshUser, profileValidated } = useAuth();

  /** Ask the server to re-read the store; the plan only changes there. Both calls
   * return the account, shown as is (code-health audit NET-19). Resolves to the plan the
   * server now holds, or null when there was no account to sync. */
  const syncSubscription = async (): Promise<PlanId | null> => {
    if (!token) return null;
    const synced = await refreshUser(api.syncSubscription);
    return synced ? planOf(synced) : null;
  };

  const devUpgrade = async (plan: PaidPlanId) => {
    if (!token) return false;
    try {
      await refreshUser((current) => api.devUpgradePro(current, plan));
      return true;
    } catch {
      return false;
    }
  };

  /** The store is set up once the server confirms the account: read the account again when
   * it was never confirmed (a launch offline), else run the set-up again (one that hung). */
  const setUpStore = async (): Promise<void> => {
    if (profileValidated && user) await configurePurchases(user.id);
    else await refreshUser();
  };

  /** The plans page reads the account as it opens: a plan that lapsed or started since the
   * phone last read it is offered as the server has it, never the cached copy's. A failed
   * read keeps the page on the copy it has. */
  const readPlan = useCallback(async (): Promise<void> => {
    if (!token) return;
    try {
      await refreshUser();
    } catch (error) {
      reportFailure("paywall_load", error);
    }
  }, [refreshUser, token]);

  return { token, user, syncSubscription, devUpgrade, setUpStore, readPlan };
}
