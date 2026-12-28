import { useCallback, useRef } from "react";

import { api } from "@/lib/api";
import { emitAppEvent } from "@/lib/appEvents";
import { isServerId } from "@/lib/serverId";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { reportFailure } from "@/lib/sentry";
import type { EditThread } from "@/features/chat/model/threadEdit";
import type { RateReply } from "@/features/chat/model/replyFeedback";
import type { Feedback } from "@/lib/api/types";

type Options = {
  token: string | null;
  chatId: string | null;
  editThread: EditThread;
  t: (key: string) => string;
};

/**
 * A thumb up or down on a reply, and a thumbs down's reasons and note: shown at once, saved, and taken
 * back with a word when it cannot be. Says whether it was sent (`RateReply`).
 */
export function useMessageFeedback({ token, chatId, editThread, t }: Options): RateReply {
  const feedback = useActionFeedbackOptional();
  // Each reply's taps, counted: only the latest tap's failure takes its rating back.
  const taps = useRef(new Map<string, number>());
  // Each reply's rating as the server last confirmed it (as loaded, before its first tap here):
  // a failed tap goes back to it, never to an earlier tap still on its way.
  const confirmed = useRef(new Map<string, Feedback>());
  return useCallback<RateReply>(
    (messageId, next, detail) => {
      // A reply the server has not saved yet (one stopped before its id came) cannot keep a
      // rating: the thumb filled and the rating never left the phone. It stays as it was, and says so.
      if (!token || !chatId || !isServerId(messageId)) {
        reportRecoverableError(feedback, t("chat.feedback_failed"));
        return false;
      }
      if (next) emitAppEvent("replyRated", { up: next === "up" });
      const tap = (taps.current.get(messageId) ?? 0) + 1;
      taps.current.set(messageId, tap);
      editThread(
        (prev) =>
          prev.map((mm) => {
            if (mm.id !== messageId) return mm;
            if (!confirmed.current.has(messageId)) confirmed.current.set(messageId, mm.feedback ?? null);
            return { ...mm, feedback: next };
          }),
        "feedback",
      );
      void api.setMessageFeedback(token, chatId, messageId, next, detail).then(
        () => {
          confirmed.current.set(messageId, next);
        },
        (error: unknown) => {
          reportFailure("message_feedback", error);
          // A newer tap on the same reply went out after this one: its rating stands, whatever it shows.
          if (taps.current.get(messageId) !== tap) return;
          const saved = confirmed.current.get(messageId) ?? null;
          editThread(
            (prev) => prev.map((mm) => (mm.id === messageId ? { ...mm, feedback: saved } : mm)),
            "feedback",
          );
          reportRecoverableError(feedback, t("chat.feedback_failed"));
        },
      );
      return true;
    },
    [token, chatId, editThread, feedback, t],
  );
}
