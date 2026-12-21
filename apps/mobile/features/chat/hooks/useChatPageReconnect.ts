import { useCallback, useEffect, useRef } from "react";
import { useFocusEffect } from "expo-router";
import { useLatestRef } from "@/lib/latestRef";
import { connectionLostAt } from "@/lib/network/reconnectRefresh";
import { drawerClosed, isDrawerOpenGlobal } from "@/features/chat/drawer/drawer";
import { pageReadAfterLoss } from "@/features/chat/model/pageReads";
import { useReconnectRefresh } from "@/lib/network/useReconnectRefresh";

type Options = {
  /** The chat on screen; none for a new chat. */
  chatId: string | null;
  /** The page is loading or a turn is under way: that read, or the turn, brings the page. */
  busy: () => boolean;
  /** `silentRefetchChat`: the newest page, even inside the stale window. */
  refetch: (chatId: string, cancelled: () => boolean, opts: { force: true }) => Promise<void>;
};

/**
 * The open chat's page, read again once the API answers after an outage, as a return from
 * the background reads it, when nothing covers it: no screen pushed over the chat, no drawer.
 * A read of it that landed since the connection was lost (a reply's page, read as the API came
 * back, before the check saw it) is that read: the page is not read again.
 */
export function useChatPageReconnect({ chatId, busy, refetch }: Options): void {
  const latest = useLatestRef({ busy, refetch });
  const pending = useRef<{ id: string; running: boolean; attempts: number; outage: number } | null>(null);
  const retry = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const flush = useCallback(function flush() {
    const work = pending.current;
    if (!work || work.running || work.attempts > 2 || retry.current || latest.current.busy() || isDrawerOpenGlobal()) return;
    if (work.outage !== connectionLostAt() || pageReadAfterLoss(work.id, work.outage)) {
      pending.current = null;
      return;
    }
    work.running = true;
    const cancelled = () => pending.current !== work || work.outage !== connectionLostAt();
    const finish = () => {
      if (cancelled()) return;
      work.running = false;
      if (pageReadAfterLoss(work.id, work.outage)) pending.current = null;
      else if (work.attempts++ < 2) {
        retry.current = setTimeout(() => {
          retry.current = undefined;
          flush();
        }, work.attempts * 5000);
      }
    };
    void latest.current.refetch(work.id, cancelled, { force: true }).then(finish, finish);
  }, [latest]);
  useFocusEffect(useCallback(() => {
    if (!chatId) return;
    const stop = drawerClosed.subscribe(flush);
    return () => {
      stop();
      pending.current = null;
      clearTimeout(retry.current);
      retry.current = undefined;
    };
  }, [chatId, flush]));
  useEffect(() => { flush(); });
  useReconnectRefresh(() => {
    if (!chatId) return;
    clearTimeout(retry.current);
    retry.current = undefined;
    pending.current = { id: chatId, running: false, attempts: 0, outage: connectionLostAt() };
    flush();
  });
}
