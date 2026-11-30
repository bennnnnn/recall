import { useCallback, useEffect, useRef, useState } from "react";
import type { TFunction } from "i18next";

import { useNetwork } from "@/contexts/NetworkContext";
import type { ActionFeedbackTone } from "@/ui/feedback/ActionBanner";
import type { IconName } from "@/ui/icons/names";

type ShowNotice = (
  message: string,
  icon?: IconName,
  tone?: ActionFeedbackTone,
  action?: { label: string; onPress: () => void },
) => void;

/**
 * A send the connection stopped: a notice over the composer says why, with Retry. Retry
 * checks the connection at once; back online, the words still in the composer are sent,
 * after the screen has seen the connection back (the send reads it from the render).
 * Nothing shows until the user tries something: a dropped second is no news.
 */
export function useOfflineRetry(showNotice: ShowNotice, t: TFunction) {
  const { isOffline, status, recheck } = useNetwork();
  const sendRef = useRef<(() => void) | null>(null);
  const [retryAt, setRetryAt] = useState(0);
  const sentFor = useRef(0);

  useEffect(() => {
    if (retryAt === 0 || isOffline || sentFor.current === retryAt) return;
    sentFor.current = retryAt;
    sendRef.current?.();
  }, [retryAt, isOffline]);

  const notifyOfflineBlocked = useCallback(function notify() {
    const message = t(status === "api_unreachable" ? "common.api_unreachable" : "common.no_internet");
    showNotice(message, "cloud-off", "warning", {
      label: t("common.retry"),
      onPress: () => {
        void recheck().then((next) => {
          if (next === "online") setRetryAt(Date.now());
          else notify();
        });
      },
    });
  }, [showNotice, status, recheck, t]);

  /** The send Retry runs: the screen's own, set after each render. */
  const setRetrySend = useCallback((send: () => void) => {
    sendRef.current = send;
  }, []);

  return { notifyOfflineBlocked, setRetrySend };
}
