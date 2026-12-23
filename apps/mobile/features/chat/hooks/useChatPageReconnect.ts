import { AppState } from "react-native";
import { onAppStateChange } from "@/lib/foregroundRefresh";
import { useCallback, useEffect, useRef } from "react";
import { useFocusEffect } from "expo-router";
import { useLatestRef } from "@/lib/latestRef";
import { backSinceLost, connectionLostAt } from "@/lib/network/outage";
import { drawerClosed, isDrawerOpenGlobal } from "@/features/chat/drawer/drawer";
import { pageReadAfterLoss } from "@/features/chat/model/pageReads";
import { useReconnectRefresh } from "@/lib/network/useReconnectRefresh";
import { reportFailure } from "@/lib/sentry";

type Options = {
  /** The chat on screen; none for a new chat. */
  chatId: string | null;
  /** The page is loading or a turn is under way: that read, or the turn, brings the page. */
  busy: () => boolean;
  /** `silentRefetchChat`: the newest page, even inside the stale window; the server's
   * Retry-After when it refused the read. */
  refetch: (chatId: string, cancelled: () => boolean, opts: { force: true; signal: AbortSignal }) => Promise<number | undefined>;
};

/**
 * The open chat's page, read again once the API answers after an outage, as a return from
 * the background reads it, when nothing covers it: no screen pushed over the chat, no drawer.
 * A chat covered when the API came back (or whose held read a pushed screen dropped) reads on
 * its return. A read of it sent since the connection was lost (a reply's page, read as the API
 * came back, before the check saw it) is that read: the page is not read again.
 */
export function useChatPageReconnect({ chatId, busy, refetch }: Options): void {
  const latest = useLatestRef({ busy, refetch, chatId });
  type Work = { id: string; running: boolean; attempts: number; outage: number; reads: AbortController };
  const pending = useRef<Work | null>(null);
  const retry = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const background = useRef(false);
  const focused = useRef(false);
  /** The chat last focused: a return to it (from a screen that covered it) is no first open. */
  const shown = useRef<string | null>(null);
  const flush = useCallback(function flush() {
    const work = pending.current;
    if (background.current || !work || work.running || work.attempts > 2 || retry.current || !focused.current) return;
    if (latest.current.busy() || isDrawerOpenGlobal()) return;
    if (work.outage !== connectionLostAt() || pageReadAfterLoss(work.id)) {
      pending.current = null;
      return;
    }
    work.running = true;
    const cancelled = () => pending.current !== work || work.outage !== connectionLostAt();
    // A refused read waits out the server's Retry-After before the next attempt; `refetch` keeps
    // it (past a covering screen too) and answers the time left without sending.
    const finish = (retryAfterMs?: number) => {
      if (pending.current !== work) return; // Queued again since: the newer work goes on.
      work.running = false;
      // Done: the page is in hand, a screen covers the chat (its return asks again), another chat
      // is open, or the connection was lost again (the API's next return asks again). Work left
      // here would hold off every later read (review of #3190).
      if (pageReadAfterLoss(work.id) || !focused.current || work.id !== latest.current.chatId ||
        work.outage !== connectionLostAt()) pending.current = null;
      else if (work.attempts++ < 2) {
        retry.current = setTimeout(() => {
          retry.current = undefined;
          flush();
        }, Math.max(work.attempts * 5000, retryAfterMs ?? 0));
      }
    };
    void latest.current.refetch(work.id, cancelled, { force: true, signal: work.reads.signal }).then(finish, (error: unknown) => {
      reportFailure("chat_refresh", error);
      finish();
    });
  }, [latest]);
  const queue = useCallback((id: string) => {
    clearTimeout(retry.current);
    retry.current = undefined;
    pending.current?.reads.abort();
    pending.current = { id, running: false, attempts: 0, outage: connectionLostAt(), reads: new AbortController() };
    flush();
  }, [flush]);
  /** The chat missed the API's return (covered, or the app away before its read went out). */
  const catchUp = useCallback((id: string) => {
    const work = pending.current;
    if (work && work.outage === connectionLostAt()) return;
    if (backSinceLost() && !pageReadAfterLoss(id)) queue(id);
  }, [queue]);
  useFocusEffect(useCallback(() => {
    if (!chatId) return;
    focused.current = true;
    // Changes while another screen had focus went unheard: read where the app is now.
    background.current = AppState.currentState === "background";
    // Back from a screen that covered it while the API came back: the read it missed. A first
    // open is not asked: its own read brings the page.
    if (shown.current === chatId) catchUp(chatId);
    shown.current = chatId;
    // The drawer closes before a screen it opened covers the chat: the read waits a tick for that.
    let closing: ReturnType<typeof setTimeout> | undefined;
    const stop = drawerClosed.subscribe(() => {
      clearTimeout(closing);
      closing = setTimeout(flush, 0);
    });
    const unsubscribe = onAppStateChange((state) => {
      background.current = state === "background";
      if (state !== "active") return;
      flush();
      catchUp(chatId);
    });
    return () => {
      stop();
      unsubscribe();
      clearTimeout(closing);
      focused.current = false;
      // Queued work and its retry go; a read already out still lands (Settings or To-do opened
      // over the chat dropped it, and the chat showed its thread from before the outage).
      if (!pending.current?.running) pending.current = null;
      clearTimeout(retry.current);
      retry.current = undefined;
    };
  }, [chatId, flush, catchUp]));
  useEffect(() => { flush(); });
  // Another chat opened, or the screen gone: a read still out for this one stops, its requests too
  // (a screen pushed over the chat lets it land).
  useEffect(() => () => pending.current?.reads.abort(), [chatId]);
  useReconnectRefresh(() => {
    if (chatId) queue(chatId);
  });
}
