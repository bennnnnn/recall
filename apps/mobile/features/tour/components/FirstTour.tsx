import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { AppState } from "react-native";
import { usePathname } from "expo-router";

import { markToured, useFirstTourDue } from "@/features/tour/model/firstTour";
import { FullScreenModal } from "@/ui/overlay/FullScreenModal";
import { useFullScreenOpen } from "@/ui/overlay/fullScreenOpen";

// Loaded only for the one account that sees it: a launch never reads the scanner or its pictures for it.
const TourPage = lazy(() => import("@/features/tour/components/TourPage").then((m) => ({ default: m.TourPage })));

/** The home settles, and a page closing over it is gone, before the tour opens. */
const OPEN_AFTER_MS = 400;

/**
 * Mounted once in the root layout: the tour, over a new account's first home, once (owner,
 * 2026-12-29). Seen as soon as it opens, so an app closed half way through does not start it again.
 */
export function FirstTour() {
  const onHome = usePathname() === "/";
  const due = useFirstTourDue();
  const [openFor, setOpenFor] = useState<string | null>(null);
  const [visible, setVisible] = useState(false);
  // Another page (the day's plans) is never covered: the tour waits for it to close.
  const covered = useFullScreenOpen();
  const ready = onHome && !covered && due !== openFor ? due : null;
  useEffect(() => {
    if (!ready) return;
    const open = () => {
      setOpenFor(ready);
      setVisible(true);
      void markToured(ready);
    };
    let back: { remove: () => void } | null = null;
    const timer = setTimeout(() => {
      // Behind the phone's own prompt (notifications, asked at sign-up), it waits for the answer.
      if (AppState.currentState !== "inactive" && AppState.currentState !== "background") open();
      else back = AppState.addEventListener("change", (state) => { if (state === "active") open(); });
    }, OPEN_AFTER_MS);
    return () => {
      clearTimeout(timer);
      back?.remove();
    };
  }, [ready]);
  const close = useCallback(() => setVisible(false), []);
  if (!openFor) return null;
  return (
    <FullScreenModal visible={visible} animationType="fade" statusBarTranslucent onRequestClose={close}>
      <Suspense fallback={null}>
        <TourPage onClose={close} />
      </Suspense>
    </FullScreenModal>
  );
}
