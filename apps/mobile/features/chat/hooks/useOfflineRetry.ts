import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { AccessibilityInfo, Platform } from "react-native";
import { useIsFocused } from "expo-router";
import { useTranslation } from "react-i18next";

import { useNetwork } from "@/contexts/NetworkContext";
import { useComposerDraftApiOptional } from "@/features/chat/context/ComposerDraftContext";
import { COMPOSER_NEW_THREAD_KEY, joinWaitingWords } from "@/features/chat/model/composerThreadDraft";
import { onAppEvent } from "@/lib/appEvents";
import { notifyWarning } from "@/lib/haptics";
import { useLatestRef } from "@/lib/latestRef";
import { connectionLineKey, registerConnectionDownNotice } from "@/lib/network/connectionLine";
import { prioritizeRecovery } from "@/lib/network/recovery";
import type { ConnectivityStatus } from "@/lib/network/probe";

/** A check that found the connection back hands its retry to the screen within this; past
 * it (a newer probe found it down again), the retry goes: it never runs unseen, minutes later. */
const RETRY_WINDOW_MS = 10_000;
/** A waiting message the chat could not take yet (a send under way, a page loading) tries again after this. */
const BUSY_RETRY_MS = 500;

/** A message sent while the connection was down: shown in the thread as waiting to send. */
export type OfflineQueued = {
  id: string;
  text: string;
  /** The composer thread it was typed in: its draft on disk keeps the words while they wait. */
  threadKey: string;
  /** Sends the line. A refusal that passes by itself (a send under way, a page loading) calls
   * `onBusy` at once and does nothing else: the message keeps waiting. Any other refusal, before
   * it showed or after, gives its words back itself (`useRestoreFailedSend`, the returned draft).
   * Settles once the send is handed over or refused. */
  send: (text: string, onBusy: () => void) => Promise<void>;
  /** Its words back to its chat's draft, joined to anything typed there since
   * (`useRestoreFailedSend`): another chat opened while it waited. */
  restore: () => void;
};

/** What the thread shows while a send or tap is stopped: the waiting message, why, and Retry. */
export type OfflineFoot = {
  statusKey?: string;
  /** The message waiting to send; none for a stopped tap (the mic, a picture). */
  text?: string;
  /** Which card: offline, or Raylem not answering; none while the connection is up (the message
   * only waits for the chat to take it). */
  cardKey: string | null;
  checking: boolean;
  onRetry: () => void;
  onCancel?: () => void;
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
 * if a check finds the connection back within the retry window, unless a message waits: that
 * one goes first, and the tap is the user's to make again. `onShow` brings the thread's end,
 * where the card is, into view on a tap, as a send does.
 */
export function useOfflineRetry(chatId: string | null, { onShow }: { onShow?: () => void } = {}) {
  const { isOffline, status, recheck } = useNetwork();
  const { t } = useTranslation();
  const focused = useIsFocused();
  const checking = useRef<Promise<ConnectivityStatus> | null>(null);
  const holdRetry = useStoppedTapRetry(chatId, focused, isOffline);
  const [stopped, setStopped] = useState(false);
  const [busy, setBusy] = useState(false);

  // Another chat opened (or the screen gone): a stopped tap's card goes.
  useLayoutEffect(() => () => setStopped(false), [chatId, focused]);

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

  const { waiting, waits, queueOfflineSend, takeWaiting, putBack } = useWaitingMessage(chatId, announce, check);

  const interval = !focused ? null : waiting ? 10_000 : chatId ? 30_000 : null;
  useEffect(() => interval ? prioritizeRecovery(interval) : undefined, [interval]);

  const notifyOfflineBlocked = useCallback((retry?: () => void) => {
    announce(false);
    setStopped(true);
    onShow?.();
    // Run later, it would go before the message already waiting.
    holdRetry(waits() ? undefined : retry, check());
  }, [announce, check, holdRetry, onShow, waits]);

  // While the chat is the screen on top: a load, upload, dictation or Live talk that got no
  // answer offline is said here, in view unless it was an older page read where the reader is.
  // The check that found the connection down already ran.
  useEffect(() => {
    if (!focused) return undefined;
    return registerConnectionDownNotice((found, { inPlace }) => {
      announce(false, found);
      setStopped(true);
      if (!inPlace) onShow?.();
    });
  }, [focused, announce, onShow]);

  /** The mic or Live talk tapped offline: the warning a stopped send gives, and the check. */
  const notifyOfflineTap = useCallback(() => {
    notifyWarning();
    notifyOfflineBlocked();
  }, [notifyOfflineBlocked]);

  const onRetry = useCallback(() => void check(), [check]);
  const onCancel = useCallback(() => {
    takeWaiting()?.restore();
  }, [takeWaiting]);
  const shown = Boolean(waiting) || (stopped && isOffline);
  const text = waiting?.text;
  const cardKey = cardKeyFor(status, Boolean(text));
  const offlineFoot = useMemo<OfflineFoot | null>(
    () => (shown ? { text, cardKey, checking: busy, onRetry, ...(waiting ? { onCancel } : {}) } : null),
    [shown, text, cardKey, busy, waiting, onRetry, onCancel],
  );

  return { notifyOfflineBlocked, notifyOfflineTap, queueOfflineSend, offlineFoot, waiting, takeWaiting, putBack };
}

/**
 * A stopped tap's action, run when the screen sees the connection back, if `found` (the tap's
 * check) found it back within the retry window of that moment. A newer tap, another chat or the
 * screen covered drops it.
 */
function useStoppedTapRetry(chatId: string | null, focused: boolean, isOffline: boolean) {
  // `foundAt`: when the check found the connection back; the retry window runs from it.
  const pending = useRef<{ foundAt: number; retry?: () => void } | null>(null);
  const offlineNow = useLatestRef(isOffline);
  const [ready, setReady] = useState<typeof pending.current>(null);

  useEffect(() => {
    if (!focused || !ready || isOffline || pending.current !== ready) return;
    setReady(null);
    pending.current = null;
    if (Date.now() - ready.foundAt <= RETRY_WINDOW_MS) ready.retry?.();
  }, [ready, isOffline, focused]);

  useLayoutEffect(() => () => {
    pending.current = null;
    setReady(null);
  }, [chatId, focused]);

  return useCallback((retry: (() => void) | undefined, found: Promise<ConnectivityStatus>) => {
    const mine = { foundAt: Number.NaN, retry };
    pending.current = mine;
    void found.then((next) => {
      if (pending.current !== mine) return; // Another chat opened, or a newer tap, meanwhile.
      if (next === "online" && offlineNow.current) {
        const back = { ...mine, foundAt: Date.now() };
        pending.current = back;
        setReady(back);
      } else pending.current = null;
    });
  }, [offlineNow]);
}

/**
 * The one message waiting in the open chat. The state draws the thread; the ref answers at once,
 * before React renders again. Another chat opened (or the screen gone), its words go back to
 * their own draft.
 */
function useWaitingMessage(chatId: string | null, announce: (waits: boolean) => void, check: () => Promise<unknown>) {
  const [waiting, setWaitingState] = useState<OfflineQueued | null>(null);
  const waitingRef = useRef<OfflineQueued | null>(null);
  // Read through a ref: a new draft api (its file read) is no new message, nor a chat left.
  const holdRef = useLatestRef(useComposerDraftApiOptional());
  // While it waits, its words are in its thread's draft on disk: the app closed, they come back.
  const setWaiting = useCallback((next: OfflineQueued | null) => {
    waitingRef.current = next;
    setWaitingState(next);
    if (next) void holdRef.current?.remember({ id: next.id, key: next.threadKey, text: next.text });
  }, [holdRef]);
  const waits = useCallback(() => waitingRef.current !== null, []);

  // A live offline message has no Retry row and is not in the restored list.
  // Move it before navigation can restore it under the deleted thread's key.
  useEffect(() => onAppEvent("chatsDeleted", ({ chatIds }) => {
    const message = waitingRef.current;
    const home = holdRef.current;
    if (!home || !message || message.threadKey === COMPOSER_NEW_THREAD_KEY) return;
    if (chatIds !== "all" && !chatIds.includes(message.threadKey)) return;
    setWaiting(null);
    if (home.getThreadKey() === COMPOSER_NEW_THREAD_KEY) {
      home.setInput(joinWaitingWords(home.inputRef.current, message.text));
    } else home.stashFailedDraftForThread(COMPOSER_NEW_THREAD_KEY, message.text, true);
    home.release(message.id, true);
  }), [holdRef, setWaiting]);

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

  return { waiting, waits, queueOfflineSend, takeWaiting, putBack };
}

/**
 * Sends the waiting message once the connection is back and the chat can take it: on screen,
 * its page read, no reply streaming, no send under way. One the chat cannot take yet (a tapped
 * line went first) keeps waiting and tries again shortly; refused for good, the send gives its
 * words back itself.
 */
export function useSendWaiting({ waiting, takeWaiting, putBack, isOffline, ready }: {
  waiting: OfflineQueued | null;
  takeWaiting: () => OfflineQueued | null;
  putBack: (message: OfflineQueued) => void;
  isOffline: boolean;
  ready: boolean;
}) {
  const focused = useIsFocused();
  const draftsReady = useComposerDraftApiOptional()?.draftsLoaded !== false;
  const [tries, setTries] = useState(0);
  useEffect(() => {
    if (!waiting || isOffline || !ready || !focused || !draftsReady) return undefined;
    const taken = takeWaiting();
    if (!taken) return undefined;
    let busy = false;
    void taken.send(taken.text, () => { busy = true; });
    if (!busy) return undefined;
    putBack(taken);
    const timer = setTimeout(() => setTries((n) => n + 1), BUSY_RETRY_MS);
    return () => clearTimeout(timer);
  }, [waiting, takeWaiting, putBack, isOffline, ready, focused, tries, draftsReady]);
}
