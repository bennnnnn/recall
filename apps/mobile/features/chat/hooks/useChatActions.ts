import { useCallback, useState } from "react";

import type { IconName } from "@/ui/icons/names";
import type { ActionFeedbackTone } from "@/ui/feedback/ActionBanner";

import { type Message } from "@/lib/api";
import { useChatManagementActions } from "@/features/chat/hooks/useChatManagementActions";
import { useChatShareMenu } from "@/features/chat/hooks/useChatShareMenu";
import { useMessageFeedback } from "@/features/chat/hooks/useMessageFeedback";
import { useSaveEmailDraft } from "@/features/chat/hooks/useSaveEmailDraft";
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

  const handleSaveEmailDraft = useSaveEmailDraft({ token, chatId, messages, editThread, t });

  const { loadTranscriptMessages, handleExportPdf, onShareFromMenu, onExportPdfFromMenu } =
    useChatShareMenu({ token, chatId, chatTitle, messages, closeMenu, showActionBanner, dismissActionBanner, t });

  const {
    renameVisible, setRenameVisible, renameText, setRenameText,
    openRename, confirmRename, togglePin, toggleArchive, confirmDelete,
  } = useChatManagementActions({
    token, chatId, chatTitle, pinned, archived, setPinned, setArchived,
    setChatTitle, closeMenu, dismissActionBanner, showActionBanner, t,
  });

  // The menu row plays the haptic; these handlers add none (one per tap).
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
    onExportPdfFromMenu,
    onRenameFromMenu,
    onTogglePinFromMenu,
    onToggleArchiveFromMenu,
    onDeleteFromMenu,
  };
}
