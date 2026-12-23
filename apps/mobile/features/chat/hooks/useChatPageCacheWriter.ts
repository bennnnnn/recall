import { useCallback, useEffect, useState } from "react";

import { isSettledThread } from "@/features/chat/model/historyWindow";
import type { Message } from "@/lib/api";
import { getCachedChat } from "@/features/chat/model/chatListCache";
import {
  keepCachedChatPage,
  markCachedChatPageStale,
} from "@/features/chat/model/messageCache";
import { noteChatPageRead } from "@/features/chat/model/pageReads";

/** The server read the shown thread rests on; none until this open's read lands. */
type ChatPageSync = {
  chatId: string;
  /**
   * Null when this open's page backs nothing: it landed after a turn that went
   * out first and was left unmerged (it may hold that turn), a turn that went
   * first stopped its read, or a Library window stopped short of a turn sent
   * over it. The chat is read again once no turn is under way.
   */
  fetchedAt: number | null;
  /** A cached Library hit stays put until an edit makes reconciliation necessary. */
  unchanged?: Message[];
};

/**
 * The read the shown thread rests on, kept in one place: a page that landed (`notePageRead`)
 * is also this sign-in's newest read of the chat (`noteChatPageRead`), so a return or the API
 * coming back within the stale window reads it no more; a page left unmerged
 * (`notePageUnmerged`) backs nothing yet.
 */
export function useChatPageSync() {
  const [sync, setSync] = useState<ChatPageSync | null>(null);
  const notePageRead = useCallback((chatId: string, fetchedAt = Date.now()) => {
    noteChatPageRead(chatId, fetchedAt);
    setSync({ chatId, fetchedAt });
  }, []);
  const notePageUnmerged = useCallback((chatId: string, unchanged?: Message[]) =>
    setSync({ chatId, fetchedAt: null, unchanged }), []);
  const clearPageSync = useCallback(() => setSync(null), []);
  return { sync, notePageRead, notePageUnmerged, clearPageSync };
}

type Options = {
  chatId: string | null;
  /** The chat the route names; while it differs from `chatId` the view is between two chats. */
  routeChatId: string | undefined;
  messages: Message[];
  /** A reply is streaming or finalizing. */
  busy: boolean;
  hasMoreOlder: boolean;
  /** The thread is a window around an older message (a Library item's), not the newest page. */
  hasMoreNewer: boolean;
  sync: ChatPageSync | null;
  /** Reads the chat and merges it into the view, setting `sync` when it does (`silentRefetchChat`). */
  resync: (chatId: string, cancelled: () => boolean, opts: { force: boolean }) => Promise<void>;
};

/**
 * Keeps the open chat's page in step with what it shows: each finished turn,
 * follow-up questions, feedback or edit is kept once the thread settles, so
 * the next open paints it at once. Until then the kept page is marked stale and
 * the next open reads the chat. A view left without a read to rest on (its page
 * unmerged) reads the chat once the turn that went first is over, again if the
 * thread changes while that read is out, until one lands.
 */
export function useChatPageCacheWriter({
  chatId, routeChatId, messages, busy, hasMoreOlder, hasMoreNewer, sync, resync,
}: Options) {
  useEffect(() => {
    if (!chatId || chatId !== routeChatId) return;
    if (
      busy || hasMoreNewer || sync?.chatId !== chatId || sync.fetchedAt === null || !isSettledThread(messages)
    ) {
      markCachedChatPageStale(chatId);
      return;
    }
    keepCachedChatPage(chatId, messages, hasMoreOlder, sync.fetchedAt, getCachedChat(chatId)?.updated_at);
  }, [chatId, routeChatId, messages, busy, hasMoreOlder, hasMoreNewer, sync]);

  // A regeneration can replace only the answer (even under the same ID).
  // An empty open followed by a jump directly to a Library hit has no
  // previous answer to replace.
  const baseline = sync?.unchanged;
  const prior = baseline && baseline !== messages ? new Map(baseline.map((row) => [row.id, row.content])) : null;
  const edited = prior && messages.some((row) =>
    (row.role === "user" || prior.size > 0) && prior.get(row.id) !== row.content);
  const unmergedChatId = sync?.fetchedAt === null && (!baseline || edited) ? sync.chatId : null;
  useEffect(() => {
    if (!unmergedChatId || unmergedChatId !== chatId || chatId !== routeChatId || busy) return;
    let cancelled = false;
    // A read that `messages` changed under is dropped (silentRefetchChat): this effect then runs again.
    void resync(unmergedChatId, () => cancelled, { force: true });
    return () => {
      cancelled = true;
    };
  }, [unmergedChatId, chatId, routeChatId, busy, messages, resync]);
}
