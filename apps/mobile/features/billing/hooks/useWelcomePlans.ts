import { useEffect, useLayoutEffect, useRef, useSyncExternalStore } from "react";
import { AppState } from "react-native";

import { useNavigationActions } from "@/contexts/NavigationActions";
import { onAppStateChange, useOnForeground } from "@/lib/foregroundRefresh";

import { useAuthOptional } from "@/contexts/AuthContext";
import type { UpgradeSource } from "@/features/billing/components/UpgradeSheet";
import { isStoreReady, subscribeStoreReady } from "@/features/billing/model/purchases";
import {
  type OfferMoment,
  takePlansOffer,
} from "@/features/billing/model/welcomePlans";
import { planOf } from "@/lib/plan";
import type { User } from "@/lib/api/types";

type Options = {
  user: User | null;
  /** A reply is being written: no offer covers it; its end is the "chatted" moment. */
  busy: boolean;
  /** Hidden chat, active composition or other UI already using the screen. */
  blocked?: boolean;
  /** Today's limit is reached: the chat explains it, so no automatic offer covers it. */
  outOfCredit: boolean;
  /** Initial usage has returned for this account: an exhausted day never gets an offer first. */
  usageReady: boolean;
  open: (source: UpgradeSource) => void;
};

/**
 * Offers a free account the plans when one is due (`welcomePlans`): as the app opens or comes
 * back and after a reply. Once the day's limit is reached, Upgrade is an explicit action
 * in the chat instead. A paid account never sees an automatic offer.
 *
 * The launch cache holds the plan last shown (`lib/auth/cachedUser.ts`), which may have changed since,
 * so nothing is offered until the server has said the plan, nor before the store can sell: RevenueCat answers no read
 * before it is set up for the account, and the sheet said "store unavailable".
 */
export function useWelcomePlans({ user, busy, blocked = false, outOfCredit, usageReady, open }: Options) {
  const openRef = useRef(open);
  const navigation = useNavigationActions();
  const revision = useRef(0);
  const unavailable = useRef(true);
  const wasBusy = useRef(busy);
  /** When this visit began: 0 for the launch, else when the app last went to the background, so a
   * tap that arrives just before the return event counts as this visit's (review of #3163). */
  const visitStart = useRef(0);
  const planKnown = useAuthOptional()?.profileValidated ?? false;
  const storeReady = useSyncExternalStore(subscribeStoreReady, isStoreReady);
  const free = planKnown && storeReady && usageReady && user !== null && planOf(user) === "free";
  useLayoutEffect(() => {
    openRef.current = open;
    unavailable.current = !free || busy || outOfCredit || blocked;
  });

  useLayoutEffect(() => {
    revision.current++;
  }, [user?.id, free, busy, outOfCredit, blocked]);

  const offerAt = useRef<(moment: OfferMoment) => void>(() => {});
  useEffect(() => {
    if (!free) {
      offerAt.current = () => {};
      return;
    }
    let live = true;
    offerAt.current = (moment) => {
      const attempt = ++revision.current;
      // A visit a notification or file opened is that screen's: the "open" offer skips it, even
      // when the plan, store and usage are known well after the tap, or the tap or file arrives
      // while the offer is read (review of #3163).
      const tapped = () => moment === "open" && navigation.externalSince(visitStart.current);
      const allowed = () => live && attempt === revision.current && !unavailable.current &&
        !tapped() && !navigation.pending() && AppState.currentState === "active";
      if (!allowed()) return;
      void takePlansOffer(moment, Date.now(), (offer) => {
        if (!allowed()) return false;
        openRef.current(offer);
        return true;
      });
    };
    offerAt.current("open");
    return () => { live = false; };
  }, [free, navigation, user?.id]);
  useEffect(() => onAppStateChange((state) => {
    if (state === "background") visitStart.current = Date.now();
  }), []);
  useOnForeground(() => offerAt.current("open"), free);

  // A reply that just finished.
  useEffect(() => {
    if (wasBusy.current && !busy) offerAt.current("chatted");
    wasBusy.current = busy;
  }, [busy]);
}
