import type { RefObject } from "react";
import type { HostInstance } from "react-native";
import { useTranslation } from "react-i18next";

import { Menu } from "@/ui/overlay/Menu";

/**
 * To-do list ⋮: start selecting, or clear every done to-do. The list is one list of sections; the views it held
 * (All, Not completed, Completed, Today) hid to-dos, and Today opened on "Nothing due today"
 * while undated ones existed.
 */
export function TodosListMenu({
  visible,
  anchorRef,
  onSelect,
  hasDone,
  onClearDone,
  onClose,
}: {
  visible: boolean;
  anchorRef: RefObject<HostInstance | null>;
  onSelect: () => void;
  /** Any done to-do, read or older: off, Clear all done to-dos has nothing to do. */
  hasDone: boolean;
  onClearDone: () => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();

  return (
    <Menu
      visible={visible}
      onClose={onClose}
      anchorRef={anchorRef}
      testID="todos-list-menu"
      items={[
        { key: "select", icon: "select", label: t("todos.menu_select"), onPress: onSelect },
        {
          key: "clear-done",
          icon: "trash",
          label: t("todos.menu_clear_done"),
          destructive: true,
          disabled: !hasDone,
          onPress: onClearDone,
          testID: "todos-clear-done",
        },
      ]}
    />
  );
}
