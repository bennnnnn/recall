import { useCallback, useEffect, useRef, useState } from "react";

import type { Message } from "@/lib/api";
import { useAccountSession } from "@/contexts/accountSession";
import { restoreUnderCheck } from "@/features/chat/model/turnStatusRead";
import { awaitedReplyOf } from "@/features/chat/model/turnReconcile";

type Options = {
  /** The chat on screen; none for a new chat. */
  chatId: string | null;
  messages: Message[];
  /**
   * The page is loading, a turn is under way, or the thread is a window around a search
   * hit: the check waits for it to end (a turn brings its own reply).
   */
  busy: boolean;
  /** `useChat`'s `followOpenedTurn`: the typing bubble, and the chat read until the reply lands. */
  follow?: (messageId: string) => void;
};

/**
 * A chat left mid-reply keeps its turn on the server (a dropped connection is no Stop), so a
 * page read before that reply is saved ends on the user's own message, with no sign one is
 * coming. After each read of the open chat's page (`noteRead`), once nothing else is under
 * way, a page that ends on the user's message, sent moments ago (`awaitedReplyOf`), has its
 * reply followed: once per message each time the chat opens, and only after a read, never for a
 * turn this view sent itself (`ChatTurnState.unanswered`).
 */
export function useOpenedTurnFollow({ chatId, messages, busy, follow }: Options): (readChatId: string) => void {
  const [read, setRead] = useState<{ chatId: string } | null>(null);
  const checked = useRef<{ chatId: string } | null>(null);
  const followed = useRef<string | null>(null);
  const noteRead = useCallback((readChatId: string) => setRead({ chatId: readChatId }), []);
  const session = useAccountSession();
  // The screen keeps this hook across chats: back in a chat after another, its question may be
  // followed again (review of #2838: the second return showed nothing).
  useEffect(() => { followed.current = null; }, [chatId]);

  useEffect(() => {
    if (!read || busy || checked.current === read) return;
    checked.current = read;
    if (read.chatId !== chatId || !follow) return;
    const messageId = awaitedReplyOf(messages, Date.now());
    if (!messageId || followed.current === messageId) return;
    // A send restored after the app closed has its own check while it runs, which hands a reply
    // still being written to the pending-reply follower: one follower per turn (review of #3190).
    const clientId = messages.find((row) => row.id === messageId)?.client_message_id;
    if (clientId && restoreUnderCheck(session, chatId, clientId)) return;
    followed.current = messageId;
    follow(messageId);
  }, [read, busy, chatId, messages, follow, session]);

  return noteRead;
}
