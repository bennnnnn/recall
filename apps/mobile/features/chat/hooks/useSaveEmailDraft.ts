import { useCallback, useEffect, useRef } from "react";

import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { patchCachedChatMessage } from "@/features/chat/model/messageCache";
import type { EditThread } from "@/features/chat/model/threadEdit";
import type { SaveEmailDraft } from "@/features/drafts/context/emailDraftPersist";
import { emailDraftPlace } from "@/features/drafts/model/emailCompose";
import { api, type Message } from "@/lib/api";
import type { Translate } from "@/lib/i18n/translate";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { reportFailure } from "@/lib/sentry";
import { isServerId } from "@/lib/serverId";

type Options = {
  token: string | null;
  chatId: string | null;
  messages: Message[];
  editThread: EditThread;
  t: Translate;
};

/** Saves an email card's edit to the draft it shows, in the reply that holds it. */
export function useSaveEmailDraft({ token, chatId, messages, editThread, t }: Options): SaveEmailDraft {
  const feedback = useActionFeedbackOptional();
  const savesRef = useRef(new Map<string, Promise<boolean>>());
  /** Each edited reply as the server last saved it: the thread shows it a render later. */
  const savedRepliesRef = useRef(new Map<string, string>());
  /** The replies shown that may hold an email, kept past their chat: a card saves its last
   * edit as it closes, when the next chat's messages are already in the list. */
  const shownRepliesRef = useRef(new Map<string, string>());
  useEffect(() => {
    for (const { id, role, content } of messages) {
      if (role === "assistant" && /email/i.test(content)) shownRepliesRef.current.set(id, content);
    }
  }, [messages]);

  return useCallback<SaveEmailDraft>(
    (messageId, draft, was) => {
      if (!token || !chatId || !isServerId(messageId)) return Promise.resolve(false);
      const shown = shownRepliesRef.current.get(messageId);
      if (shown === undefined) return Promise.resolve(false);
      // The card owns its unsaved fields. Never infer success from a React
      // state updater (which can run later or twice), or cache an unsaved edit.
      // Serialize writes so a slow earlier request cannot win on the server.
      const key = `${chatId}:${messageId}`;
      const pending = savesRef.current.get(key) ?? Promise.resolve(true);
      const saving = pending.then(async () => {
        try {
          const place = emailDraftPlace(savedRepliesRef.current.get(key) ?? shown, was);
          if (place < 0) throw new Error("no such draft in the reply");
          const { to, subject, body } = draft;
          const { content } = await api.updateMessageEmail(token, chatId, messageId, { place, to, subject, body });
          savedRepliesRef.current.set(key, content);
          editThread((prev) => prev.map((row) => (row.id === messageId ? { ...row, content } : row)), "email_draft_saved");
          void patchCachedChatMessage(chatId, messageId, { content });
          return true;
        } catch (error) {
          reportFailure("email_draft", error);
          reportRecoverableError(feedback, t("chat.email_card_save_failed"));
          return false;
        }
      });
      savesRef.current.set(key, saving);
      void saving.then(() => {
        if (savesRef.current.get(key) === saving) savesRef.current.delete(key);
      });
      return saving;
    },
    [token, chatId, editThread, feedback, t],
  );
}
