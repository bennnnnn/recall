import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AccessibilityInfo } from "react-native";
import { useTranslation } from "react-i18next";

import { useNetwork } from "@/contexts/NetworkContext";
import { notifyWarning } from "@/lib/haptics";
import { useLatestRef } from "@/lib/latestRef";
import { connectionLineKey, registerConnectionDownNotice } from "@/lib/network/connectionLine";
import type { ConnectivityStatus } from "@/lib/network/probe";

/** A check that found the connection back hands its retry to the screen within this; past
 * it (a newer probe found it down again), the retry goes: it never runs unseen, minutes later. */
const RETRY_WINDOW_MS = 10_000;

/** A message sent while the connection was down: shown in the thread as waiting to send. */
export type OfflineQueued = {
  text: string;
  /** Sends the line now; false when it was refused (offline again, out of messages, busy). */
  send: (text: string) => Promise<boolean>;
  /** Puts the words back in an empty composer: a send refused for another reason keeps them. */
  restore: (text: string) => void;
};

/** What the thread shows while a send or tap is stopped: the waiting message, why, and Retry. */
export type OfflineFoot = {
  /** The message waiting to send; none for a stopped tap (the mic, a picture). */
  text?: string;
  /** Why (`connectionLineKey`): offline, or Raylem not answering. */
  lineKey: string;
  checking: boolean;
  onRetry: () => void;
};

/**
 * What the connection stopped, said where it happened (the owner, 2026-12-18, after ChatGPT):
 * nothing shows until the user tries. A message sent offline leaves the composer and waits in
 * the thread ("Waiting to send", with a card saying why and Retry); it goes out by itself once
 * the connection is back, and one then refused for another reason returns to the composer. A
 * stopped tap (the mic, Live talk, a picture, a send with a file) shows the card while offline,
 * keeps its draft, and runs again if a check finds the connection back within the retry window.
 * Each chat keeps its own waiting message; another chat opened does not lose it.
 */
export function useOfflineRetry(chatId: string | null) {
  const { isOffline, status, recheck } = useNetwork();
  const { t } = useTranslation();
  const pending = useRef<{ retry?: () => void } | null>(null);
  const checking = useRef<Promise<ConnectivityStatus> | null>(null);
  const offlineNow = useLatestRef(isOffline);
  const [retryAt, setRetryAt] = useState(0);
  const ranFor = useRef(0);
  const key = chatId ?? "";
  const [waiting, setWaiting] = useState<ReadonlyMap<string, OfflineQueued>>(() => new Map());
  const waitingRef = useLatestRef(waiting);
  const [stopped, setStopped] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (retryAt === 0 || isOffline || ranFor.current === retryAt) return;
    ranFor.current = retryAt;
    const retry = pending.current?.retry;
    pending.current = null;
    if (Date.now() - retryAt <= RETRY_WINDOW_MS) retry?.();
  }, [retryAt, isOffline]);

  useEffect(() => () => {
    pending.current = null;
    setStopped(false);
  }, [chatId]);

  // Back online: the card goes, and this chat's waiting message is sent.
  const queued = waiting.get(key);
  useEffect(() => {
    if (isOffline) return;
    setStopped(false);
    if (!queued) return;
    setWaiting((map) => without(map, key));
    void queued.send(queued.text).then((sent) => {
      // Refused offline again, it queued itself anew: the words are in the thread, not lost.
      if (!sent && waitingRef.current.get(key)?.text !== queued.text) queued.restore(queued.text);
    });
  }, [isOffline, queued, key, waitingRef]);

  const check = useCallback(() => {
    setBusy(true);
    checking.current ??= recheck().finally(() => {
      checking.current = null;
      setBusy(false);
    });
    return checking.current;
  }, [recheck]);

  const announce = useCallback(() => {
    const line = connectionLineKey(status);
    if (line) AccessibilityInfo.announceForAccessibility(t(line));
  }, [status, t]);

  const notifyOfflineBlocked = useCallback((retry?: () => void) => {
    announce();
    setStopped(true);
    const mine = { retry };
    pending.current = mine;
    void check().then((next) => {
      if (pending.current !== mine) return; // Another chat opened, or a newer tap, meanwhile.
      if (next === "online" && offlineNow.current) setRetryAt(Date.now());
      else pending.current = null;
    });
  }, [announce, check, offlineNow]);

  // A load, upload, dictation or Live talk that got no answer offline is said here too; the
  // check that found the connection down already ran, so this only shows the card.
  useEffect(() => registerConnectionDownNotice(() => {
    announce();
    setStopped(true);
  }), [announce]);

  const queueOfflineSend = useCallback((message: OfflineQueued) => {
    announce();
    setWaiting((map) => new Map(map).set(key, message));
    void check();
  }, [announce, check, key]);

  /** The mic or Live talk tapped offline: the warning a stopped send gives, and the check. */
  const notifyOfflineTap = useCallback(() => {
    notifyWarning();
    notifyOfflineBlocked();
  }, [notifyOfflineBlocked]);

  const onRetry = useCallback(() => void check(), [check]);
  const lineKey = connectionLineKey(status) ?? "common.api_unreachable";
  const shown = Boolean(queued) || (stopped && isOffline);
  const text = queued?.text;
  const offlineFoot = useMemo<OfflineFoot | null>(
    () => (shown ? { text, lineKey, checking: busy, onRetry } : null),
    [shown, text, lineKey, busy, onRetry],
  );

  return { notifyOfflineBlocked, notifyOfflineTap, queueOfflineSend, offlineFoot };
}

function without(map: ReadonlyMap<string, OfflineQueued>, key: string): ReadonlyMap<string, OfflineQueued> {
  const next = new Map(map);
  next.delete(key);
  return next;
}
