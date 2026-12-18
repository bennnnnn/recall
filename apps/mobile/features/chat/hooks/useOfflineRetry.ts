import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AccessibilityInfo, Platform } from "react-native";
import { useIsFocused } from "expo-router";
import { useTranslation } from "react-i18next";

import { useNetwork } from "@/contexts/NetworkContext";
import { notifyWarning } from "@/lib/haptics";
import { useLatestRef } from "@/lib/latestRef";
import { connectionLineKey, registerConnectionDownNotice } from "@/lib/network/connectionLine";
import type { ConnectivityStatus } from "@/lib/network/probe";

/** A check that found the connection back hands its retry to the screen within this; past
 * it (a newer probe found it down again), the retry goes: it never runs unseen, minutes later. */
const RETRY_WINDOW_MS = 10_000;
/** A waiting message the chat could not take yet (a send under way, a page loading) tries again after this. */
const BUSY_RETRY_MS = 500;

/** A message sent while the connection was down: shown in the thread as waiting to send. */
export type OfflineQueued = {
  text: string;
  /** Sends the line; false when refused before it showed (`restore` is then the caller's). A
   * refusal that passes by itself (a send under way, a page loading) calls `onBusy` at once and
   * does nothing else: the message keeps waiting. A refusal after it showed returns its words
   * itself (`useRestoreFailedSend`). */
  send: (text: string, onBusy: () => void) => Promise<boolean>;
  /** Its words back to its chat's draft: an empty composer takes them, a typed draft stays
   * and the user is told (`useRestoreFailedSend`). */
  restore: () => void;
};

/** What the thread shows while a send or tap is stopped: the waiting message, why, and Retry. */
export type OfflineFoot = {
  /** The message waiting to send; none for a stopped tap (the mic, a picture). */
  text?: string;
  /** Which card: offline, or Raylem not answering; none while the connection is up (the message
   * only waits for the chat to take it). */
  cardKey: string | null;
  checking: boolean;
  onRetry: () => void;
};

/** The card's words for a connection status: none online; Raylem unreachable says the message
 * will send when it's back only when one waits. */
function cardKeyFor(status: ConnectivityStatus, waits: boolean): string | null {
  const why = connectionLineKey(status);
  if (!why) return null;
  if (why === "common.no_internet") return "chat.offline_card";
  return waits ? "chat.unreachable_card" : "chat.unreachable_card_plain";
}

/**
 * What the connection stopped, said where it happened (the owner, 2026-12-18, after ChatGPT):
 * nothing shows until the user tries. A message sent offline leaves the composer and waits in
 * the thread ("Waiting to send", a card saying why, Retry); `useSendWaiting` sends it once the
 * connection is back and the chat can take it. One message waits, in the open chat only: a
 * second send keeps its words in the composer, and leaving the chat returns the waiting words
 * to its draft, so nothing ever sends unseen later. A stopped tap (the mic, Live talk, a
 * picture, a send with a file) shows the card while offline, keeps its draft, and runs again
 * if a check finds the connection back within the retry window.
 */
export function useOfflineRetry(chatId: string | null) {
  const { isOffline, status, recheck } = useNetwork();
  const { t } = useTranslation();
  const focused = useIsFocused();
  const pending = useRef<{ retry?: () => void } | null>(null);
  const checking = useRef<Promise<ConnectivityStatus> | null>(null);
  const offlineNow = useLatestRef(isOffline);
  const [retryAt, setRetryAt] = useState(0);
  const ranFor = useRef(0);
  const [stopped, setStopped] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (retryAt === 0 || isOffline || ranFor.current === retryAt) return;
    ranFor.current = retryAt;
    const retry = pending.current?.retry;
    pending.current = null;
    if (Date.now() - retryAt <= RETRY_WINDOW_MS) retry?.();
  }, [retryAt, isOffline]);

  // Another chat opened (or the screen gone): a stopped tap's card and retry go.
  useEffect(() => () => {
    pending.current = null;
    setStopped(false);
  }, [chatId]);

  // Back online, nothing waiting: a stopped tap's card goes.
  useEffect(() => {
    if (!isOffline) setStopped(false);
  }, [isOffline]);

  const check = useCallback(() => {
    setBusy(true);
    checking.current ??= recheck().finally(() => {
      checking.current = null;
      setBusy(false);
    });
    return checking.current;
  }, [recheck]);

  const statusRef = useLatestRef(status);
  // VoiceOver hears it here, once; TalkBack reads the card's live region. A check that just found
  // the connection down passes what it found: the screen has not read it yet.
  const announce = useCallback((waits: boolean, found?: ConnectivityStatus) => {
    if (Platform.OS !== "ios") return;
    const key = cardKeyFor(found ?? statusRef.current, waits) ?? cardKeyFor("api_unreachable", waits);
    if (key) AccessibilityInfo.announceForAccessibility(t(key));
  }, [statusRef, t]);

  const notifyOfflineBlocked = useCallback((retry?: () => void) => {
    announce(false);
    setStopped(true);
    const mine = { retry };
    pending.current = mine;
    void check().then((next) => {
      if (pending.current !== mine) return; // Another chat opened, or a newer tap, meanwhile.
      if (next === "online" && offlineNow.current) setRetryAt(Date.now());
      else pending.current = null;
    });
  }, [announce, check, offlineNow]);

  // While the chat is the screen on top: a load, upload, dictation or Live talk that got no
  // answer offline is said here. The check that found the connection down already ran.
  useEffect(() => {
    if (!focused) return undefined;
    return registerConnectionDownNotice((found) => {
      announce(false, found);
      setStopped(true);
    });
  }, [focused, announce]);

  const { waiting, queueOfflineSend, takeWaiting, putBack } = useWaitingMessage(chatId, announce, check);

  /** The mic or Live talk tapped offline: the warning a stopped send gives, and the check. */
  const notifyOfflineTap = useCallback(() => {
    notifyWarning();
    notifyOfflineBlocked();
  }, [notifyOfflineBlocked]);

  const onRetry = useCallback(() => void check(), [check]);
  const shown = Boolean(waiting) || (stopped && isOffline);
  const text = waiting?.text;
  const cardKey = cardKeyFor(status, Boolean(text));
  const offlineFoot = useMemo<OfflineFoot | null>(
    () => (shown ? { text, cardKey, checking: busy, onRetry } : null),
    [shown, text, cardKey, busy, onRetry],
  );

  return { notifyOfflineBlocked, notifyOfflineTap, queueOfflineSend, offlineFoot, waiting, takeWaiting, putBack };
}

/**
 * The one message waiting in the open chat. The state draws the thread; the ref answers at once,
 * before React renders again. Another chat opened (or the screen gone), its words go back to
 * their own draft.
 */
function useWaitingMessage(chatId: string | null, announce: (waits: boolean) => void, check: () => Promise<unknown>) {
  const [waiting, setWaitingState] = useState<OfflineQueued | null>(null);
  const waitingRef = useRef<OfflineQueued | null>(null);
  const setWaiting = useCallback((next: OfflineQueued | null) => {
    waitingRef.current = next;
    setWaitingState(next);
  }, []);

  useEffect(() => () => {
    const left = waitingRef.current;
    if (!left) return;
    setWaiting(null);
    left.restore();
  }, [chatId, setWaiting]);

  /** False when a message already waits: the new words stay in the composer. */
  const queueOfflineSend = useCallback((message: OfflineQueued): boolean => {
    if (waitingRef.current) return false;
    announce(true);
    setWaiting(message);
    void check();
    return true;
  }, [announce, check, setWaiting]);

  /** The waiting message, taken to be sent: it leaves the thread at once. */
  const takeWaiting = useCallback((): OfflineQueued | null => {
    const taken = waitingRef.current;
    if (taken) setWaiting(null);
    return taken;
  }, [setWaiting]);
  /** A message taken that the chat could not take yet waits again, unless another took its place. */
  const putBack = useCallback((message: OfflineQueued) => {
    if (!waitingRef.current) setWaiting(message);
  }, [setWaiting]);

  return { waiting, queueOfflineSend, takeWaiting, putBack };
}

/**
 * Sends the waiting message once the connection is back and the chat can take it: on screen,
 * its page read, no reply streaming, no send under way. One the chat cannot take yet (a tapped
 * line went first) keeps waiting and tries again shortly; refused for good before it showed, its
 * words go back to its draft; refused after, the failed send returns them itself.
 */
export function useSendWaiting({ waiting, takeWaiting, putBack, isOffline, ready }: {
  waiting: OfflineQueued | null;
  takeWaiting: () => OfflineQueued | null;
  putBack: (message: OfflineQueued) => void;
  isOffline: boolean;
  ready: boolean;
}) {
  const focused = useIsFocused();
  const [tries, setTries] = useState(0);
  useEffect(() => {
    if (!waiting || isOffline || !ready || !focused) return undefined;
    const taken = takeWaiting();
    if (!taken) return undefined;
    let busy = false;
    const sending = taken.send(taken.text, () => { busy = true; });
    if (busy) {
      putBack(taken);
      const timer = setTimeout(() => setTries((n) => n + 1), BUSY_RETRY_MS);
      return () => clearTimeout(timer);
    }
    void sending.then((sent) => {
      if (!sent) taken.restore();
    });
    return undefined;
  }, [waiting, takeWaiting, putBack, isOffline, ready, focused, tries]);
}
