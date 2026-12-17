import { useCallback, type MutableRefObject } from "react";

import type { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { api } from "@/lib/api";
import type { LiveTalkSpeakEvent } from "@/features/speech/model/liveTalkEvents";
import type { createInOrder, LiveTalkTurn } from "@/features/speech/model/liveTalkTurns";
import {
  liveTalkErrorGate, liveTalkSaveEndsCall, liveTalkSaveFailedKey,
  type LiveTalkGate, type LiveTalkStatus,
} from "@/features/speech/model/liveTalkLogic";
import { reportRecoverableError } from "@/lib/reportRecoverableError";

/** A turn handed on to be saved, with the chat and call it was spoken in. */
export type CompletedTurn = LiveTalkTurn & { chatId: string | null; callId: string | null };


type Options = {
  token: string | null;
  status: LiveTalkStatus | null;
  setStatus: (status: LiveTalkStatus) => void;
  inOrder: ReturnType<typeof createInOrder>;
  callIdRef: MutableRefObject<string | null>;
  closeRef: MutableRefObject<() => void>;
  newMessageCountRef: MutableRefObject<number>;
  onScrollToLatest: () => void;
  onFirstReply: (chatId?: string | null) => void;
  applyEvent: (event: LiveTalkSpeakEvent, turnId: string) => void;
  alertForGate: (gate: LiveTalkGate) => void;
  feedback: ReturnType<typeof useActionFeedbackOptional>;
  t: (key: string) => string;
};

/** A turn's settled line, with the minutes left as the newest status says them. */
function turnSettled(next: LiveTalkStatus | null, last: LiveTalkStatus | null): LiveTalkSpeakEvent {
  return {
    type: "done",
    remaining: next?.remaining ?? last?.remaining ?? 0,
    limit: next?.limit ?? last?.limit ?? 0,
    user_message: null,
    assistant_message: null,
  };
}

/** Saves completed transcripts in call order and settles their displayed status independently of audio. */
export function useLiveTalkPersistence({
  token, status, setStatus, inOrder, callIdRef, closeRef, newMessageCountRef,
  onScrollToLatest, onFirstReply, applyEvent, alertForGate, feedback, t,
}: Options) {
  return useCallback(
    async (completed: CompletedTurn) => {
      newMessageCountRef.current += Number(Boolean(completed.userText)) + Number(Boolean(completed.assistantText));
      onScrollToLatest();
      // Persistence, title generation, memory extraction, todo extraction, and
      // RAG indexing stay outside the audio path. Snapshot the completed turn
      // so a later utterance cannot mutate what gets saved.
      if (token && completed.chatId && completed.callId && (completed.userText || completed.assistantText)) {
        const save = { chatId: completed.chatId, callId: completed.callId, turnId: completed.id };
        void inOrder(() => api.persistRealtimeLiveTalkTurn(token, {
          ...save, userText: completed.userText, assistantText: completed.assistantText,
        }))
          .then((saved) => {
            // Reconcile this turn in place, never replace the whole thread
            // with a delayed list fetch while the next utterance is streaming.
            if (saved) applyEvent({ type: "done", remaining: 0, limit: 0,
              user_message: saved.user_message, assistant_message: saved.assistant_message }, completed.id);
          })
          .catch((error: unknown) => {
            const gate = liveTalkErrorGate(error);
            if (!liveTalkSaveEndsCall(gate)) {
              reportRecoverableError(feedback, t(liveTalkSaveFailedKey(gate)));
            } else if (callIdRef.current === completed.callId) {
              // Once: the hang-up's own save of the last turn is refused the same way.
              closeRef.current();
              alertForGate(gate);
            }
          });
      }

      try {
        const next = token ? await api.liveTalkStatus(token) : status;
        if (next) setStatus(next);
        applyEvent(turnSettled(next, status), completed.id);
        onFirstReply(completed.chatId);
      } catch {
        console.warn("[live-talk] could not refresh status after a turn");
        // Voice already succeeded. A status refresh failure must not make the
        // completed turn look failed.
        applyEvent(turnSettled(null, status), completed.id);
      }
    },
    [alertForGate, applyEvent, feedback, inOrder, newMessageCountRef, onFirstReply, onScrollToLatest, status, t, token, callIdRef, closeRef, setStatus],
  );

}
