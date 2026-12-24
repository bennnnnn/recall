import type { ChatScreenMenuSheetsProps } from "@/features/chat/components/ChatScreenMenuSheets";
import type { MenuLiveTalk } from "@/features/chat/model/liveTalkFromMenu";

/** What the chat's actions (useChatActions) hold for the header menu and its sheets. */
type MenuActions = {
  menuVisible: boolean;
  setMenuVisible: (visible: boolean) => void;
  onShareFromMenu: () => void;
  onExportPdfFromMenu: () => void;
  onRenameFromMenu: () => void;
  onTogglePinFromMenu: () => void;
  onToggleArchiveFromMenu: () => void;
  onDeleteFromMenu: () => void;
  renameVisible: boolean;
  renameText: string;
  setRenameText: (text: string) => void;
  setRenameVisible: (visible: boolean) => void;
  confirmRename: () => Promise<unknown>;
};

/** The menu and rename sheet's props from the chat's actions and the chat on screen;
 * the header's anchor ref is passed on its own, never read while rendering. `liveTalk`
 * opens a call in this chat (the menu closes itself before a row's action); greyed while the
 * chat is busy (`liveTalkFromMenu`). */
export function chatMenuSheetProps(
  actions: MenuActions,
  chat: Pick<ChatScreenMenuSheetsProps, "chatTitle" | "pinned" | "archived">,
  liveTalk: MenuLiveTalk,
): Omit<ChatScreenMenuSheetsProps, "menuAnchorRef"> {
  return {
    chatTitle: chat.chatTitle,
    pinned: chat.pinned,
    archived: chat.archived,
    menuVisible: actions.menuVisible,
    onCloseMenu: () => actions.setMenuVisible(false),
    liveTalk,
    onShare: actions.onShareFromMenu,
    onExportPdf: actions.onExportPdfFromMenu,
    onRename: actions.onRenameFromMenu,
    onTogglePin: actions.onTogglePinFromMenu,
    onToggleArchive: actions.onToggleArchiveFromMenu,
    onDelete: actions.onDeleteFromMenu,
    renameVisible: actions.renameVisible,
    renameText: actions.renameText,
    onRenameTextChange: actions.setRenameText,
    onCloseRename: () => actions.setRenameVisible(false),
    onConfirmRename: () => void actions.confirmRename(),
  };
}
