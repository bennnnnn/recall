import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { AppState, Keyboard } from "react-native";
import { usePathname } from "expo-router";

import { useAuthOptional } from "@/contexts/AuthContext";
import { markToured, useFirstTourDue } from "@/features/tour/model/firstTour";
import { onAppEvent } from "@/lib/appEvents";
import { FullScreenModal } from "@/ui/overlay/FullScreenModal";
import { useCountWelcomePage, useFullScreenOpen } from "@/ui/overlay/fullScreenOpen";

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
  // Someone already typing on the home (its chats were slow to load), or who has sent something,
  // a scanned photo too, is not interrupted.
  const [busyFor, setBusyFor] = useState<string | null>(null);
  const id = useAuthOptional()?.user?.id;
  // Signed out under it, the page goes with its account.
  const shown = visible && id === openFor;
  useCountWelcomePage(shown);
  useEffect(() => {
    if (!id || !onHome || covered) return;
    const sub = Keyboard.addListener("keyboardDidShow", () => setBusyFor(id));
    return () => sub.remove();
  }, [covered, id, onHome]);
  useEffect(() => (id ? onAppEvent("replyAsked", () => setBusyFor(id)) : undefined), [id]);
  const ready = onHome && !covered && due !== openFor && due !== busyFor ? due : null;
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
    <FullScreenModal visible={shown} animationType="fade" statusBarTranslucent onRequestClose={close}>
      <Suspense fallback={null}>
        <TourPage onClose={close} />
      </Suspense>
    </FullScreenModal>
  );
}
