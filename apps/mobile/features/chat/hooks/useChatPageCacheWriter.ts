import { useCallback, useEffect, useState } from "react";

import { isSettledThread } from "@/features/chat/model/historyWindow";
import type { Message } from "@/lib/api";
import { getCachedChat } from "@/features/chat/model/chatListCache";
import {
  keepCachedChatPage,
  markCachedChatPageStale,
} from "@/features/chat/model/messageCache";
import { noteChatPageRead } from "@/features/chat/model/pageReads";
import type { ReadStamp } from "@/lib/network/outage";

/** The server read the shown thread rests on; none until this open's read lands. */
type ChatPageSync = {
  chatId: string;
  /**
   * Null when this open's page landed after a turn that went out first and was
   * left unmerged (it may hold that turn): the chat is read again once no turn
   * is under way.
   */
  fetchedAt: number | null;
};

/**
 * The read the shown thread rests on, kept in one place: a page that landed (`notePageRead`)
 * is also this sign-in's newest read of the chat (`noteChatPageRead`), stamped as it was sent.
 * A return within the stale window then reads it no more, unless the connection was lost after
 * that read went out; the API coming back reads it again unless it was sent since the loss
 * (`pageReadAfterLoss`). A page left unmerged (`notePageUnmerged`) backs nothing yet.
 */
export function useChatPageSync() {
  const [sync, setSync] = useState<ChatPageSync | null>(null);
  const notePageRead = useCallback((chatId: string, stamp: ReadStamp) => {
    noteChatPageRead(chatId, stamp);
    setSync({ chatId, fetchedAt: stamp.at });
  }, []);
  const notePageUnmerged = useCallback((chatId: string) => setSync({ chatId, fetchedAt: null }), []);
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
  resync: (chatId: string, cancelled: () => boolean, opts: { force: boolean }) => Promise<unknown>;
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

  const unmergedChatId = sync?.fetchedAt === null ? sync.chatId : null;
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
