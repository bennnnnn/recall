import { useEffect, useLayoutEffect, useRef, useSyncExternalStore } from "react";
import { AppState } from "react-native";

import { useAuthOptional } from "@/contexts/AuthContext";
import type { UpgradeSource } from "@/features/billing/components/UpgradeSheet";
import { isStoreReady, subscribeStoreReady } from "@/features/billing/model/purchases";
import {
  type OfferMoment,
  takePlansOffer,
} from "@/features/billing/model/welcomePlans";
import { planOf } from "@/lib/plan";
import type { User } from "@/lib/api/types";
import { isWelcomePageOpen } from "@/ui/overlay/fullScreenOpen";

type Options = {
  user: User | null;
  /** A reply is being written: no offer covers it; its end is the "chatted" moment. */
  busy: boolean;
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
export function useWelcomePlans({ user, busy, outOfCredit, usageReady, open }: Options) {
  const openRef = useRef(open);
  const busyRef = useRef(busy);
  const outOfCreditRef = useRef(outOfCredit);
  const wasBusy = useRef(busy);
  const planKnown = useAuthOptional()?.profileValidated ?? false;
  const storeReady = useSyncExternalStore(subscribeStoreReady, isStoreReady);
  const free = planKnown && storeReady && usageReady && user !== null && planOf(user) === "free";
  useLayoutEffect(() => {
    openRef.current = open;
    busyRef.current = busy;
    outOfCreditRef.current = outOfCredit;
  });

  const offerAt = useRef<(moment: OfferMoment) => void>(() => {});
  useEffect(() => {
    if (!free) {
      offerAt.current = () => {};
      return;
    }
    let live = true;
    offerAt.current = (moment) => {
      // Nor over a new account's tour: the offer is kept for the next time.
      if (busyRef.current || outOfCreditRef.current || isWelcomePageOpen()) return;
      void takePlansOffer(moment).then((offer) => {
        if (live && offer && !busyRef.current && !outOfCreditRef.current && !isWelcomePageOpen()) openRef.current(offer);
      });
    };
    offerAt.current("open");
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "active") offerAt.current("open");
    });
    return () => {
      live = false;
      sub.remove();
    };
  }, [free]);

  // A reply that just finished.
  useEffect(() => {
    if (wasBusy.current && !busy) offerAt.current("chatted");
    wasBusy.current = busy;
  }, [busy]);
}
