import { useCallback } from "react";

import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { exportChatAsPdf, shareChatAsText } from "@/features/chat/model/chatExport";
import { useShareChatLink } from "@/features/sharing/hooks/useShareChatLink";
import { api, type Message } from "@/lib/api";
import type { Translate } from "@/lib/i18n/translate";
import { useLatestRef } from "@/lib/latestRef";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import type { IconName } from "@/ui/icons/names";

type Options = {
  token: string | null;
  chatId: string | null;
  chatTitle: string | null;
  /** The loaded page, the transcript of a chat not saved yet. */
  messages: Message[];
  closeMenu: () => void;
  showActionBanner: (message: string, icon?: IconName) => void;
  dismissActionBanner: () => void;
  t: Translate;
};

/** The chat ⋮ menu's Share (a public link), Export as text and Export as PDF. */
export function useChatShareMenu({
  token, chatId, chatTitle, messages, closeMenu, showActionBanner, dismissActionBanner, t,
}: Options) {
  const feedback = useActionFeedbackOptional();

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

  return { loadTranscriptMessages, handleExportPdf, onShareFromMenu, onExportTextFromMenu, onExportPdfFromMenu };
}
