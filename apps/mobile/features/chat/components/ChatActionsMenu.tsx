import { useEffect, useMemo, useState, type RefObject } from "react";
import { Keyboard, type HostInstance } from "react-native";
import { useTranslation } from "react-i18next";

import type { MenuLiveTalk } from "@/features/chat/model/liveTalkFromMenu";
import { Menu, type MenuEntry } from "@/ui/overlay/Menu";

type Props = {
  visible: boolean;
  title: string | null;
  pinned: boolean;
  archived?: boolean;
  /** The ⋮ button in the chat header. */
  anchorRef?: RefObject<HostInstance | null>;
  /** Or where a drawer row was long-pressed. */
  anchorPoint?: { x: number; y: number } | null;
  onClose: () => void;
  /** Live talk in this chat (the chat header's ⋮ only, never the drawer); greyed while it waits. */
  liveTalk?: MenuLiveTalk;
  /** A public link to the chat, in the OS share sheet. */
  onShare: () => void;
  /** The chat as a PDF. */
  onExportPdf?: () => void;
  onRename: () => void;
  onTogglePin: () => void;
  onToggleArchive?: () => void;
  onDelete: () => void;
  /** Drawer only — enter multi-select with this chat checked. */
  onSelectChats?: () => void;
};

/** Chat ⋮ and drawer long-press: one popover with the conversation's actions. */
export function ChatActionsMenu({
  visible,
  title,
  pinned,
  archived = false,
  anchorRef,
  anchorPoint,
  onClose,
  liveTalk,
  onShare,
  onExportPdf,
  onRename,
  onTogglePin,
  onToggleArchive,
  onDelete,
  onSelectChats,
}: Props) {
  const { t } = useTranslation();

  useEffect(() => {
    if (visible) Keyboard.dismiss();
  }, [visible]);

  const rows = useMemo(() => {
    const rows: MenuEntry[] = [];
    if (liveTalk) {
      rows.push({
        key: "live-talk", icon: "live-talk", label: t("chat.live_talk_a11y"), onPress: liveTalk.onPress, disabled: liveTalk.disabled,
      });
    }
    rows.push({ key: "share", icon: "share", label: t("common.share"), onPress: onShare });
    if (onExportPdf) {
      rows.push({ key: "export-pdf", icon: "file-text", label: t("chat.export_pdf"), onPress: onExportPdf });
    }
    rows.push({ key: "rename", icon: "pencil", label: t("chat.rename"), onPress: onRename });
    if (!archived) {
      rows.push({
        key: "pin",
        icon: pinned ? "pin-off" : "pin",
        label: pinned ? t("chat.unpin") : t("chat.pin"),
        onPress: onTogglePin,
      });
    }
    if (onToggleArchive) {
      rows.push({
        key: "archive",
        icon: archived ? "unarchive" : "archive",
        label: archived ? t("chat.unarchive") : t("chat.archive"),
        onPress: onToggleArchive,
      });
    }
    if (onSelectChats) {
      rows.push({ key: "select", icon: "select", label: t("drawer.select"), onPress: onSelectChats });
    }
    rows.push({
      key: "delete",
      icon: "trash",
      label: t("common.delete"),
      onPress: onDelete,
      destructive: true,
    });
    return rows;
  }, [
    archived,
    onDelete,
    onExportPdf,
    liveTalk,
    onRename,
    onSelectChats,
    onShare,
    onToggleArchive,
    onTogglePin,
    pinned,
    t,
  ]);
  // The card fades out as it was: a row's action (a call opening, a pin) changes nothing on it.
  const [closingRows, setClosingRows] = useState(rows);
  if (visible && closingRows !== rows) setClosingRows(rows);
  const items = visible ? rows : closingRows;

  return (
    <Menu
      visible={visible}
      onClose={onClose}
      items={items}
      title={title ?? undefined}
      anchorRef={anchorRef}
      anchorPoint={anchorPoint}
      testID="chat-actions-menu"
    />
  );
}
