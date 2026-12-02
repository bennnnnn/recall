import { useCallback, useEffect, useRef, useState } from "react";
import type { TFunction } from "i18next";

import { useNetwork } from "@/contexts/NetworkContext";
import { ACTION_BANNER_WITH_ACTION_MS } from "@/lib/feedbackTiming";
import type { ConnectivityStatus } from "@/lib/network/probe";
import type { ActionFeedbackTone } from "@/ui/feedback/ActionBanner";
import type { IconName } from "@/ui/icons/names";

/** A check that found the connection back hands its retry to the screen within this; past
 * it (a newer probe found it down again), the retry goes: it never runs unseen, minutes later. */
const RETRY_WINDOW_MS = 10_000;

type ShowNotice = (
  message: string,
  icon?: IconName,
  tone?: ActionFeedbackTone,
  action?: { label: string; onPress: () => void },
) => void;

/**
 * An action the connection stopped (a send, a tapped line, a picture's Try again): a notice
 * over the composer says why, with Retry. Retry checks the connection at once; back online,
 * the stopped action runs again, after the screen has seen the connection back (the action
 * reads it from the render). An action that hands no retry gets the check alone. Opening
 * another chat drops the retry and the notice: it was that chat's. Nothing shows until the
 * user tries something: a dropped second is no news.
 */
export function useOfflineRetry(
  showNotice: ShowNotice,
  dismissNotice: () => void,
  t: TFunction,
  chatId: string | null,
) {
  const { isOffline, status, recheck } = useNetwork();
  const pending = useRef<{ retry?: () => void; shownAt: number } | null>(null);
  const [retryAt, setRetryAt] = useState(0);
  const ranFor = useRef(0);

  useEffect(() => {
    if (retryAt === 0 || isOffline || ranFor.current === retryAt) return;
    ranFor.current = retryAt;
    const retry = pending.current?.retry;
    pending.current = null;
    if (Date.now() - retryAt <= RETRY_WINDOW_MS) retry?.();
  }, [retryAt, isOffline]);

  useEffect(() => () => {
    // Still on screen (its time not up, Retry not tapped): it goes with its chat.
    if (pending.current && Date.now() - pending.current.shownAt < ACTION_BANNER_WITH_ACTION_MS) dismissNotice();
    pending.current = null;
  }, [chatId, dismissNotice]);

  const notifyOfflineBlocked = useCallback(function notify(retry?: () => void, down?: ConnectivityStatus) {
    const why = down ?? status;
    pending.current = { retry, shownAt: Date.now() };
    showNotice(t(why === "api_unreachable" ? "common.api_unreachable" : "common.no_internet"), "cloud-off", "warning", {
      label: t("common.retry"),
      onPress: () => {
        const mine = pending.current;
        if (mine) mine.shownAt = 0; // Tapping Retry closed it.
        void recheck().then((next) => {
          if (pending.current !== mine) return; // Another chat opened meanwhile.
          if (next === "online") setRetryAt(Date.now());
          else notify(retry, next);
        });
      },
    });
  }, [showNotice, status, recheck, t]);

  return { notifyOfflineBlocked };
}
