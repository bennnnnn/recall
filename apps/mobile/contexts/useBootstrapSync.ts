import { useEffect, useLayoutEffect, useRef, useSyncExternalStore, type Dispatch, type RefObject, type SetStateAction } from "react";

import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { getDeviceTimezone } from "@/lib/datetime/deviceTimezone";
import {
  configurePurchases,
  isPurchasesConfigured,
  isStoreReady,
  registerPlanChangeListener,
  subscribeStoreReady,
  type StoreTrialEnd,
} from "@/features/billing/model/purchases";
import { getSessionGeneration } from "@/lib/auth/session";
import { api, type User } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { emitAppEvent } from "@/lib/appEvents";
import { onPhoneClockChange } from "@/lib/datetime/phoneClock";
import { onAppStateChange } from "@/lib/foregroundRefresh";
import { trackZoneReport } from "@/lib/datetime/zoneReport";
import { useLatestRef } from "@/lib/latestRef";
import { reportFailure } from "@/lib/sentry";
import { useLocationSync } from "@/contexts/useLocationSync";

/** The trial reminder follows the store's trial, loaded only once the store speaks. After a
 * sign-out the store's next update is the anonymous user's, with no trial: it is taken away. */
function followTrial(trial: StoreTrialEnd | null): void {
  void import("@/features/billing/model/trialReminder").then(({ followStoreTrial }) => followStoreTrial(trial));
}

type Options = {
  token: string | null;
  user: User | null;
  setUser: Dispatch<SetStateAction<User | null>>;
};

/** The zone report this hook keeps across its effect's runs (see the zone effect). */
type ZoneReport = {
  flight: Promise<void> | null;
  /** Something asked for a report while one was in flight. */
  again: boolean;
  /** A zone the server refused as unknown. */
  refused: string | null;
  /** The current run's report, which a report that lands calls when asked `again`. */
  latest: (() => void) | null;
};

/** Post-login side effects — timezone, location, push sync, RevenueCat. */
export function useBootstrapSync({ token, user, setUser }: Options): void {
  const userId = user?.id;
  const timezone = user?.timezone;
  const location = user?.location;
  const locationEnabled = user?.location_enabled;
  const pushEnabled = user?.push_notifications_enabled ?? false;
  const feedback = useActionFeedbackOptional();
  // Keyed on the sign-in, not the token: the access token refreshes hourly, and each
  // sync reads the newest one from this ref (code-health audit NET-11). On the token,
  // the location sync took a GPS fix and a reverse geocode every hour.
  const tokenRef = useLatestRef(token);
  // The plan the server holds now (`/auth/me`, or a sync's answer).
  const serverPlanRef = useLatestRef(user?.plan);
  const signedIn = Boolean(token);
  // The zone the server has: the profile's, or the one its last answer gave.
  const serverZone = useRef(timezone);
  useLayoutEffect(() => { serverZone.current = timezone; });
  const zoneReport = useRef<ZoneReport>({ flight: null, again: false, refused: null, latest: null });
  // The phone's zone, sent the moment it differs from the server's: at sign-in, when the OS
  // reports a change (a new zone while the app runs) and on each return to the foreground
  // (a flight). Quiet hours, push timing and every to-do's notify_at read the server's copy.
  useEffect(() => {
    if (!signedIn || !userId) return;
    const generation = getSessionGeneration();
    let cancelled = false;
    const active = () => !cancelled && generation === getSessionGeneration();
    const state = zoneReport.current;
    const report = (): void => {
      if (!active()) return;
      // One report at a time; the zone is read again once it lands.
      if (state.flight) {
        state.again = true;
        return;
      }
      const deviceTz = getDeviceTimezone();
      const token = tokenRef.current;
      if (!token || deviceTz === serverZone.current || deviceTz === state.refused) return;
      const flight = (async () => {
        try {
          const updated = await api.updateMe(token, { timezone: deviceTz });
          if (!active()) return;
          serverZone.current = updated.timezone;
          setUser((current) => current?.id === userId
            ? { ...current, timezone: updated.timezone } : current);
          emitAppEvent("userUpdated", { fields: ["timezone"] });
        } catch (error) {
          // A name the server does not know is not sent again on every return.
          if (error instanceof ApiRequestError && error.status === 422) state.refused = deviceTz;
          if (active()) console.warn("[bootstrap] timezone sync failed");
        } finally {
          state.flight = null;
          if (state.again) {
            state.again = false;
            state.latest?.();
          }
        }
      })();
      state.flight = flight;
      trackZoneReport(flight);
    };
    state.latest = report;
    report();
    const stopNative = onPhoneClockChange(report);
    const stopForeground = onAppStateChange((_state, returned) => {
      if (returned) report();
    });
    return () => {
      cancelled = true;
      if (state.latest === report) state.latest = null;
      stopNative();
      stopForeground();
    };
  }, [signedIn, userId, timezone, setUser, tokenRef]);

  useLocationSync({ signedIn, userId, location, locationEnabled, tokenRef, setUser });

  useEffect(() => {
    if (!signedIn || !userId) return;
    const generation = getSessionGeneration();
    let cancelled = false;
    let cleanup: (() => void) | undefined;
    void import("@/features/notifications/model/pushNotifications").then(({ attachPushForegroundSync }) => {
      const token = tokenRef.current;
      if (cancelled || generation !== getSessionGeneration() || !token) return;
      // Gate push registration on user.push_notifications_enabled — without
      // this, the backend holds a live push token for a user who opted out
      // and keeps sending them notifications. When disabled, the sync
      // unregisters the token instead of registering it. It never asks for the OS
      // permission (a reminder's save or a switch in Settings → Notifications does),
      // and without it leaves the account's settings alone: allowing later registers.
      cleanup = attachPushForegroundSync(
        token,
        pushEnabled,
        // Hourly token refreshes and cold starts re-attach; one sync per account
        // every 12 hours is enough.
        userId,
        feedback,
      );
    }).catch(() => {});
    return () => {
      cancelled = true;
      cleanup?.();
    };
  }, [signedIn, userId, pushEnabled, feedback, tokenRef]);

  useStorePlanSync({ signedIn, userId, setUser, tokenRef, serverPlanRef });
}

type StorePlanSync = {
  signedIn: boolean;
  userId: string | undefined;
  setUser: Dispatch<SetStateAction<User | null>>;
  tokenRef: RefObject<string | null>;
  /** The plan the server holds now: the store's is sent only when it differs. */
  serverPlanRef: RefObject<User["plan"] | undefined>;
};

/** RevenueCat is set up once per signed-in user; the plan sync reads the newest token. */
function useStorePlanSync({ signedIn, userId, setUser, tokenRef, serverPlanRef }: StorePlanSync): void {
  // Ready later than here when a set-up that failed is run again (the plans page's Retry).
  const storeReady = useSyncExternalStore(subscribeStoreReady, isStoreReady);
  useEffect(() => {
    if (!signedIn || !userId || !isPurchasesConfigured()) return;
    void configurePurchases(userId).catch((error: unknown) => reportFailure("store", error));
  }, [signedIn, userId]);
  useEffect(() => {
    if (!signedIn || !userId || !storeReady) return;
    const generation = getSessionGeneration();
    let cancelled = false;
    const active = () => !cancelled && generation === getSessionGeneration();
    let cleanup: (() => void) | undefined;
    void (async () => {
      if (!active() || !isPurchasesConfigured()) return;
      // Keep the backend plan in sync when the store's entitlement differs
      // from the server's (a purchase / restore / expiry it has not heard of).
      // The webhook may fail or lag; this listener closes the gap without
      // relying on a manual sync. A launch whose store agrees with /auth/me
      // sends nothing. The REST call auto-refreshes the access token on 401,
      // so a stale token is fine.
      cleanup =
        (await registerPlanChangeListener(() => {
          if (!active()) return;
          // M3: merge only the plan's fields — setUser replaces the entire
          // user object and bypasses the generation guard in updateUser,
          // so a slow sync can overwrite an in-flight profile patch (e.g.
          // timezone toggle snaps back).
          const current = tokenRef.current;
          if (!current) return;
          void api
            .syncSubscription(current)
            .then((updated) => {
              if (!active()) return;
              // The plan and what it unlocks travel together, or locks stay wrong
              // until the next /auth/me.
              setUser((prev) => prev?.id === userId
                ? { ...prev, plan: updated.plan, features: updated.features } : prev);
            })
            .catch(() => {});
        }, followTrial, () => serverPlanRef.current)) ?? undefined;
      if (!active()) {
        cleanup?.();
        cleanup = undefined;
      }
    })().catch(() => {});
    return () => {
      cancelled = true;
      cleanup?.();
    };
  }, [signedIn, userId, storeReady, setUser, tokenRef, serverPlanRef]);
}
