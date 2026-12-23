import { useAccountSession } from "@/contexts/accountSession";
import { claimSeen, noteClaim, noteQuestion, readTurnStatus, refusable } from "@/features/chat/model/turnStatusRead";
import { useCallback, useEffect, useRef } from "react";

import { prioritizeRecovery, waitForRecovery } from "@/lib/network/recovery";
import { api, type Message } from "@/lib/api";
import { useComposerDraftApiOptional } from "@/features/chat/context/ComposerDraftContext";
import { noteChatPageRead } from "@/features/chat/model/pageReads";
import { readStamp, type ReadStamp } from "@/lib/network/outage";
import { isGone } from "@/lib/api/gone";
import { forgetChatIfGone } from "@/features/chat/model/chatGone";
import {
  knownServerIds,
  pollDroppedTurn,
  savedQuestion,
  type DroppedTurnResult,
} from "@/features/chat/model/turnReconcile";

type Options = {
  token: string | null;
  chatId: string | null;
  isCurrentView: () => boolean;
  /** The messages on screen now. */
  messages: () => Message[];
  /** The turn's attempt number, and whether it is still streaming. */
  confirmed?: (id: string) => void;
  clientMessageId: () => string | undefined;
  attempt: () => number;
  streaming: () => boolean;
};

/** One follow: `claimed`, the stream showed the server took the turn (the reducer's word, as the
 * follow began); `awaiting`, the user's message whose reply is followed when it is on screen
 * already (a chat opened mid-turn); `polls` and `pollMs` as `pollDroppedTurn`'s. */
type Follow = { claimed: boolean; awaiting?: string; polls?: number; pollMs?: (poll: number) => number };

/**
 * Follows a turn the server took after its connection dropped: reload the chat
 * until the reply lands. The streaming bubble stays up meanwhile; Stop, a new
 * send or leaving the chat ends the wait without a settle. `awaiting` names the user's
 * message whose reply is followed when it is on screen already (a chat opened mid-turn).
 */
export function useDroppedTurnReconcile({
  token, chatId, isCurrentView, messages, attempt, streaming, clientMessageId, confirmed,
}: Options) {
  const session = useAccountSession();
  const release = useComposerDraftApiOptional()?.release;
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), [isCurrentView, chatId]);
  useEffect(() => { if (!streaming()) active.current?.abort(); });
  return useCallback(
    (settle: (result: DroppedTurnResult) => void, { claimed, awaiting, polls, pollMs }: Follow) => {
      if (!token || !chatId) {
        settle({ state: "unknown", page: null });
        return;
      }
      const followed = attempt();
      const clientId = awaiting ? messages().find((row) => row.id === awaiting)?.client_message_id : clientMessageId();
      if (!clientId && !awaiting) {
        settle({ state: "unknown", page: null });
        return;
      }
      const known = knownServerIds(messages());
      active.current?.abort();
      const controller = new AbortController();
      active.current = controller;
      const current = () => isCurrentView() && attempt() === followed && streaming();
      // The turn's ledger holds the claim: the stream's word, and any read's that saw it. A chat
      // opened mid-turn shows its question saved.
      if (clientId && claimed) noteClaim(session, chatId, clientId);
      let questionSaved = Boolean(awaiting) || Boolean(clientId && savedQuestion(messages(), clientId));
      if (clientId && questionSaved) noteQuestion(session, chatId, clientId);
      let pageSent: ReadStamp | null = null; // When the page the result holds was asked for.
      // Bound real elapsed time too, including slow reads and Retry-After. A turn the server
      // took (or whose question a read saw) is "processing" then; with none (offline throughout),
      // it is unknown, and Retry comes at once.
      const deadline = setTimeout(() => {
        controller.abort();
        const taken = clientId ? questionSaved || claimSeen(session, chatId, clientId) : false;
        if (current()) settle({ state: taken ? "processing" : "unknown", page: null, questionSaved });
      }, 55_000);
      const endPriority = prioritizeRecovery(12_000);
      const handleGone = (error: unknown): never => {
        if (!controller.signal.aborted && current() && isGone(error)) {
          controller.abort();
          // Queue the captured send before the synchronous deletion listener returns drafts.
          settle({ state: "gone", page: null, questionSaved });
          forgetChatIfGone(chatId, error);
        }
        throw error;
      };
      void pollDroppedTurn({
        wait: (ms, minimum) => waitForRecovery(ms, controller.signal, minimum),
        target: clientId ? {
          clientId,
          refusable: () => refusable(session, chatId, clientId),
          read: async () => {
            const status = await readTurnStatus(session, token, chatId, clientId, controller.signal).catch(handleGone);
            if (!controller.signal.aborted && current() && status.messages.some((row) => row.client_message_id === clientId)) {
              questionSaved = true;
              release?.(clientId);
              confirmed?.(clientId);
            }
            return status;
          },
        } : undefined,
        awaiting,
        fetchPage: async (limit) => {
          const sent = readStamp();
          const { messages } = await api.listMessages(token, chatId, { limit, signal: controller.signal }).catch(handleGone);
          pageSent = sent;
          return messages;
        },
        known,
        stillWaiting: () => !controller.signal.aborted && current(),
        polls,
        pollMs,
      }).then((result) => {
        if (active.current === controller) active.current = null;
        endPriority();
        clearTimeout(deadline);
        if (controller.signal.aborted || !current()) return;
        if (result?.page && pageSent) noteChatPageRead(chatId, pageSent);
        if (!result) return;
        // Polls run out with no answer about a turn the server took: it is at work, as at the deadline.
        if (result.state === "unknown" && clientId && (questionSaved || claimSeen(session, chatId, clientId))) {
          settle({ ...result, state: "processing", questionSaved });
        } else if (result.state === "processing" && questionSaved) {
          settle({ ...result, questionSaved: true });
        } else settle(result);
      });
    },
    [session, release, token, chatId, isCurrentView, messages, attempt, streaming, clientMessageId, confirmed],
  );
}
