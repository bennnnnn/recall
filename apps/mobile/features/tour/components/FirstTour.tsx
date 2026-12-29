import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { usePathname } from "expo-router";

import { firstTourSeen, useFirstTourDue } from "@/features/tour/model/firstTour";
import { FullScreenModal } from "@/ui/overlay/FullScreenModal";

// Loaded only for the one account that sees it: a launch never reads the scanner or its pictures for it.
const TourPage = lazy(() => import("@/features/tour/components/TourPage").then((m) => ({ default: m.TourPage })));

/**
 * Mounted once in the root layout: the tour, over a new account's first home, once (owner,
 * 2026-12-29). Seen as soon as it opens, so an app closed half way through does not start it again.
 */
export function FirstTour() {
  const onHome = usePathname() === "/";
  const due = useFirstTourDue() && onHome;
  const [open, setOpen] = useState(false);
  const [shown, setShown] = useState(false);
  useEffect(() => {
    if (!due) return;
    setOpen(true);
    setShown(true);
    void firstTourSeen.set(true);
  }, [due]);
  const close = useCallback(() => setOpen(false), []);
  if (!shown) return null;
  return (
    <FullScreenModal visible={open} animationType="fade" statusBarTranslucent onRequestClose={close}>
      <Suspense fallback={null}>
        <TourPage onClose={close} />
      </Suspense>
    </FullScreenModal>
  );
}
