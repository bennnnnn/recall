import { useAuth } from "@/contexts/AuthContext";
import { welcomeToPro } from "@/features/billing/model/proWelcome";
import { configurePurchases } from "@/features/billing/model/purchases";
import { api } from "@/lib/api";
import { type PaidPlanId, type PlanId, planOf } from "@/lib/plan";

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

  /** A development build's switch, standing in for the store: the same welcome to Pro. */
  const devUpgrade = async (plan: PaidPlanId) => {
    if (!token) return false;
    const before = user ? planOf(user) : null;
    try {
      await refreshUser((current) => api.devUpgradePro(current, plan));
      if (user && before === "free") void welcomeToPro(user.id, false);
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

  return { token, user, syncSubscription, devUpgrade, setUpStore };
}
