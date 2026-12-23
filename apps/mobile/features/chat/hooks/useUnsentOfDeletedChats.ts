import { useEffect, type RefObject } from "react";

import { useComposerDraftApiOptional } from "@/features/chat/context/ComposerDraftContext";
import type { ChatTurnEvent, ChatTurnState } from "@/features/chat/model/chatTurnCore";
import type { RejectedSend } from "@/features/chat/model/sendLogic";
import { giveBackToNewChat } from "@/features/chat/model/openedPage";
import { onAppEvent } from "@/lib/appEvents";
import { useLatestRef } from "@/lib/latestRef";

/**
 * A send the server refused, or one still being checked, waits under Retry on its chat. Once that chat is deleted (on
 * another device, found by the refusal itself, or here), nothing reaches it any more: its
 * unsent turns go back to New chat's composer, text and file, and leave the chat (review of
 * #2621: a message typed into a chat deleted on the laptop was lost). The turns of every chat
 * deleted at once go back together: New chat's slot takes one draft, and a second give-back
 * found it taken and was lost (review of #2834).
 */
export function useUnsentOfDeletedChats(turn: RefObject<ChatTurnState>, step: (event: ChatTurnEvent) => void): void {
  const composer = useLatestRef(useComposerDraftApiOptional());
  useEffect(() => onAppEvent("chatsDeleted", ({ chatIds }) => {
    // What the deleted chats still check goes under Retry first, whichever read found the
    // deletion: the open chat's live, followed and checked sends, and sends restored after a
    // restart (review of #3190: each reader queued its own, and another reader's 404 lost it;
    // a live send, sent or still connecting, was stopped by the forced navigation and lost).
    const deleted = (chatId: string | null) => chatId !== null && (chatIds === "all" || chatIds.includes(chatId));
    const open = turn.current;
    if (deleted(open.chatId) && (open.following || open.checking.size || (open.pending && !open.pending.takenBack))) step({ type: "chat_gone" });
    for (const item of composer.current?.restored ?? []) {
      // A sibling lookup can release a confirmed send before React renders the shorter list.
      if (!composer.current?.isOutgoing(item.id)) continue;
      if (deleted(item.key)) step({ type: "restore_outgoing", chatId: item.key, id: item.id, text: item.text });
    }
    const unsent: RejectedSend[] = [];
    for (const chatId of chatIds === "all" ? [...turn.current.rejected.keys()] : chatIds) {
      const turns = turn.current.rejected.get(chatId);
      if (!turns?.length) continue;
      unsent.push(...turns);
      step({ type: "rejected_dropped", chatId });
    }
    // In the order they were sent, whichever chat: the newest file is the one kept.
    unsent.sort((a, b) => (a.sentAt ?? 0) - (b.sentAt ?? 0));
    if (unsent.length > 0) giveBackToNewChat(unsent, composer.current);
    for (const item of unsent) {
      if (item.options.offlineId) composer.current?.release(item.options.offlineId, true);
    }
  }), [turn, step, composer]);
}
