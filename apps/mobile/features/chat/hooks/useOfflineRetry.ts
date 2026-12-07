import { useCallback, useEffect, useRef, useState } from "react";
import { AccessibilityInfo } from "react-native";
import { useTranslation } from "react-i18next";

import { useNetwork } from "@/contexts/NetworkContext";
import { notifyWarning } from "@/lib/haptics";
import { useLatestRef } from "@/lib/latestRef";
import { connectionLineKey } from "@/lib/network/connectionLine";
import type { ConnectivityStatus } from "@/lib/network/probe";

/** A check that found the connection back hands its retry to the screen within this; past
 * it (a newer probe found it down again), the retry goes: it never runs unseen, minutes later. */
const RETRY_WINDOW_MS = 10_000;

/**
 * An action the connection stopped (a send, a tapped line, a picture; the mic and Live talk):
 * nothing pops up, the composer's connection line already says why (`lib/network/connectionLine.ts`),
 * and the words stay in the composer. The tap is announced to VoiceOver and TalkBack, which do
 * not hear a line that did not change, and checks the connection at once; back online, a send,
 * tapped line or picture runs again, after the screen has seen the connection back (the action
 * reads it from the render). Still down, nothing more happens: the line stays until it returns.
 * Taps while a check is on its way share it (one probe, not one a tap). A check that answers after
 * the screen already saw the connection back drops its retry: the user could act on their own
 * then (a line tapped again went out). Opening another chat drops the retry: it was that chat's.
 */
export function useOfflineRetry(chatId: string | null) {
  const { isOffline, status, recheck } = useNetwork();
  const { t } = useTranslation();
  const pending = useRef<{ retry?: () => void } | null>(null);
  const checking = useRef<Promise<ConnectivityStatus> | null>(null);
  const offlineNow = useLatestRef(isOffline);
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
    pending.current = null;
  }, [chatId]);

  const notifyOfflineBlocked = useCallback((retry?: () => void) => {
    const line = connectionLineKey(status);
    if (line) AccessibilityInfo.announceForAccessibility(t(line));
    const mine = { retry };
    pending.current = mine;
    checking.current ??= recheck().finally(() => { checking.current = null; });
    void checking.current.then((next) => {
      if (pending.current !== mine) return; // Another chat opened, or a newer tap, meanwhile.
      if (next === "online" && offlineNow.current) setRetryAt(Date.now());
      else pending.current = null;
    });
  }, [recheck, status, t, offlineNow]);

  /** The mic or Live talk tapped offline: the warning a stopped send gives, and the check. */
  const notifyOfflineTap = useCallback(() => {
    notifyWarning();
    notifyOfflineBlocked();
  }, [notifyOfflineBlocked]);

  return { notifyOfflineBlocked, notifyOfflineTap };
}
