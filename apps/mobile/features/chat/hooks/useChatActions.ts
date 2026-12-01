import { useCallback, useRef, useState } from "react";

import type { IconName } from "@/ui/icons/names";
import type { ActionFeedbackTone } from "@/ui/feedback/ActionBanner";

import { api, type Message } from "@/lib/api";
import { patchCachedChatMessage } from "@/features/chat/model/messageCache";
import { exportChatAsPdf, shareChatAsText } from "@/features/chat/model/chatExport";
import { useChatManagementActions } from "@/features/chat/hooks/useChatManagementActions";
import { useShareChatLink } from "@/features/sharing/hooks/useShareChatLink";
import { useMessageFeedback } from "@/features/chat/hooks/useMessageFeedback";
import { fullEmailText } from "@/features/drafts/model/emailCompose";
import { replaceFirstClosedFenceBody } from "@/lib/fence/scan";
import type { EmailDraft } from "@/lib/richBlocks";
import { isServerId } from "@/lib/serverId";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { useLatestRef } from "@/lib/latestRef";
import type { EditThread } from "@/features/chat/model/threadEdit";
import type { Translate } from "@/lib/i18n/translate";

type Options = {
  token: string | null;
  chatId: string | null;
  chatTitle: string | null;
  messages: Message[];
  pinned: boolean;
  setPinned: React.Dispatch<React.SetStateAction<boolean>>;
  archived: boolean;
  setArchived: React.Dispatch<React.SetStateAction<boolean>>;
  setChatTitle: React.Dispatch<React.SetStateAction<string | null>>;
  editThread: EditThread;
  t: Translate;
};

/** The chat's banner over the composer; `tone` colours its icon (a refusal "error", else "success"). */
type NoticeAction = { label: string; onPress: () => void };
type ChatActionBanner = { message: string; icon?: IconName; tone?: ActionFeedbackTone; action?: NoticeAction };

export function useChatActions({
  token,
  chatId,
  chatTitle,
  messages,
  pinned,
  setPinned,
  archived,
  setArchived,
  setChatTitle,
  editThread,
  t,
}: Options) {
  const feedback = useActionFeedbackOptional();
  const messagesRef = useLatestRef(messages);
  const emailSavesRef = useRef(new Map<string, Promise<boolean>>());
  const [menuVisible, setMenuVisible] = useState(false);
  const [actionBanner, setActionBanner] = useState<ChatActionBanner | null>(null);

  const showActionBanner = useCallback(
    (message: string, icon?: IconName, tone?: ActionFeedbackTone, action?: NoticeAction) => {
      setActionBanner({ message, icon, tone, action });
    },
    [],
  );

  const dismissActionBanner = useCallback(() => setActionBanner(null), []);

  const closeMenu = useCallback(() => setMenuVisible(false), []);

  const handleFeedback = useMessageFeedback({ token, chatId, editThread, t });

  const handleSaveEmailDraft = useCallback(
    (messageId: string, draft: EmailDraft): Promise<boolean> => {
      if (!token || !chatId || !isServerId(messageId)) return Promise.resolve(false);
      const fenceBody = fullEmailText(draft);
      const message = messagesRef.current.find((m) => m.id === messageId);
      if (!message || message.role !== "assistant" ||
          replaceFirstClosedFenceBody(message.content, "email", fenceBody) == null) {
        return Promise.resolve(false);
      }
      // The card owns its unsaved fields. Never infer success from a React
      // state updater (which can run later or twice), or cache an unsaved edit.
      // Serialize writes so a slow earlier request cannot win on the server.
      const key = `${chatId}:${messageId}`;
      const pending = emailSavesRef.current.get(key) ?? Promise.resolve(true);
      const saving = pending.then(async () => {
        try {
        const updated = await api.updateMessageEmail(token, chatId, messageId, {
          to: draft.to,
          subject: draft.subject,
          body: draft.body,
        });
        editThread(
          (prev) => prev.map((mm) => (mm.id === messageId ? { ...mm, content: updated.content } : mm)),
          "email_draft_saved",
        );
        void patchCachedChatMessage(chatId, messageId, { content: updated.content });
        return true;
      } catch {
        reportRecoverableError(feedback, t("chat.email_card_save_failed"));
        return false;
      }
      });
      emailSavesRef.current.set(key, saving);
      void saving.then(() => {
        if (emailSavesRef.current.get(key) === saving) emailSavesRef.current.delete(key);
      });
      return saving;
    },
    [token, chatId, editThread, feedback, t, messagesRef],
  );

  /**
   * Every message in the chat. A failed read throws: the loaded page is not the whole
   * chat, and a PDF or share of it would pass for one (code-health audit CLAR-08).
   */
  const loadTranscriptMessages = useCallback(async () => {
    if (!token || !chatId) return messages;
    return api.listAllMessages(token, chatId);
  }, [token, chatId, messages]);

  const failWith = useCallback((key: string) => reportRecoverableError(feedback, t(key)), [feedback, t]);
  const handleExportPdf = useCallback(
    () =>
      exportChatAsPdf(chatTitle, loadTranscriptMessages, {
        preparing: () => showActionBanner(t("chat.status.preparing"), "file-text"),
        ready: dismissActionBanner,
        fail: failWith,
      }),
    [chatTitle, dismissActionBanner, loadTranscriptMessages, showActionBanner, failWith, t],
  );

  const {
    renameVisible, setRenameVisible, renameText, setRenameText,
    openRename, confirmRename, togglePin, toggleArchive, confirmDelete,
  } = useChatManagementActions({
    token, chatId, chatTitle, pinned, archived, setPinned, setArchived,
    setChatTitle, closeMenu, dismissActionBanner, showActionBanner, t,
  });

  // The menu row plays the haptic; these handlers add none (one per tap).
  // A link made after the user moved to another chat opens no share sheet over it.
  const chatIdRef = useLatestRef(chatId);
  const sameChatShown = useCallback(() => chatIdRef.current === chatId, [chatIdRef, chatId]);
  const shareLink = useShareChatLink({
    token,
    showBanner: showActionBanner,
    dismissBanner: dismissActionBanner,
    current: sameChatShown,
  });

  /** ⋮ Share makes the chat's public link and opens the OS share menu with it. */
  const onShareFromMenu = useCallback(() => {
    closeMenu();
    if (chatId) shareLink({ id: chatId, title: chatTitle });
    else failWith("share.link_failed");
  }, [closeMenu, chatId, chatTitle, shareLink, failWith]);

  /** ⋮ Export as text opens the OS share menu with the chat as text. */
  const onExportTextFromMenu = useCallback(() => {
    closeMenu();
    void shareChatAsText(chatTitle, loadTranscriptMessages, failWith);
  }, [closeMenu, chatTitle, loadTranscriptMessages, failWith]);

  const onExportPdfFromMenu = useCallback(() => {
    closeMenu();
    void handleExportPdf();
  }, [closeMenu, handleExportPdf]);

  const onRenameFromMenu = useCallback(() => {
    closeMenu();
    openRename();
  }, [closeMenu, openRename]);

  const onTogglePinFromMenu = useCallback(() => {
    closeMenu();
    void togglePin();
  }, [closeMenu, togglePin]);

  const onToggleArchiveFromMenu = useCallback(() => {
    closeMenu();
    void toggleArchive();
  }, [closeMenu, toggleArchive]);

  const onDeleteFromMenu = useCallback(() => {
    closeMenu();
    confirmDelete();
  }, [closeMenu, confirmDelete]);

  return {
    menuVisible,
    setMenuVisible,
    renameVisible,
    renameText,
    setRenameText,
    setRenameVisible,
    actionBanner,
    showActionBanner,
    dismissActionBanner,
    closeMenu,
    handleFeedback,
    handleSaveEmailDraft,
    loadTranscriptMessages,
    handleExportPdf,
    openRename,
    confirmRename,
    togglePin,
    toggleArchive,
    confirmDelete,
    onShareFromMenu,
    onExportTextFromMenu,
    onExportPdfFromMenu,
    onRenameFromMenu,
    onTogglePinFromMenu,
    onToggleArchiveFromMenu,
    onDeleteFromMenu,
  };
}
