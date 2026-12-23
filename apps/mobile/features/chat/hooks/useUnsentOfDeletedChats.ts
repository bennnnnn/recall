import { useEffect, type RefObject } from "react";

import { useComposerDraftApiOptional } from "@/features/chat/context/ComposerDraftContext";
import type { ChatTurnEvent, ChatTurnState } from "@/features/chat/model/chatTurnCore";
import { serverTookSend } from "@/features/chat/model/chatTurnState";
import type { PendingSend } from "@/features/chat/model/sendLogic";
import { giveBackToNewChat } from "@/features/chat/model/openedPage";
import { onAppEvent } from "@/lib/appEvents";
import { useLatestRef } from "@/lib/latestRef";

/**
 * A send the server refused waits under Retry on its chat. Once that chat is deleted (on
 * another device, found by the refusal itself, or here), nothing reaches it any more: its
 * unsent turns go back to New chat's composer, text and file, and leave the chat (review of
 * #2621: a message typed into a chat deleted on the laptop was lost). The turns of every chat
 * deleted at once go back together: New chat's slot takes one draft, and a second give-back
 * found it taken and was lost (review of #2834).
 */
export function useUnsentOfDeletedChats(turn: RefObject<ChatTurnState>, step: (event: ChatTurnEvent) => void): void {
  const composer = useLatestRef(useComposerDraftApiOptional());
  useEffect(() => onAppEvent("chatsDeleted", ({ chatIds }) => {
    const unsent: PendingSend[] = [];
    // An early send can leave the page waiter before a 404 arrives. Use the live
    // turn here, before the forced Stop, so a start frame or token counts.
    const state = turn.current;
    const pending = state.pending;
    if (state.chatId && (chatIds === "all" || chatIds.includes(state.chatId)) &&
      pending && !pending.takenBack && !serverTookSend(state, pending)) {
      // The superseded page may have released a waiter before connection.
      // Its retry, if any, is still in the queue until dispatch.
      if (!pending.dispatched && pending.retryingRejected) pending.takenBack = "page";
      else unsent.push(pending);
    }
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
