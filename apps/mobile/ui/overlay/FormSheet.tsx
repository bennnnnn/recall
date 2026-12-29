import type { ReactNode } from "react";
import { StyleSheet, View } from "react-native";
import { useTranslation } from "react-i18next";

import { Space } from "@/lib/theme/space";

import { Sheet } from "./Sheet";
import { SheetFormBar } from "./SheetFormBar";

type Props = {
  visible: boolean;
  title: string;
  /** Ignores a close while saving: turning the sheet's dismissal off remounts its fields. */
  onClose: () => void;
  onSave: () => void;
  /** Save's word when it is another one ("Submit", "Sign in"). */
  saveLabel?: string;
  saving?: boolean;
  /** Nothing to save yet. */
  saveDisabled?: boolean;
  /** Kept in view over the keyboard with the row, while the body scrolls. */
  pinned?: ReactNode;
  children: ReactNode;
  testID?: string;
};

/**
 * Every popup the user fills in and saves: its fields first, then one row under them with
 * Cancel, its title and Save, in view above the keyboard.
 */
export function FormSheet({
  visible, title, onClose, onSave, saveLabel, saving, saveDisabled, pinned, children, testID,
}: Props) {
  const { t } = useTranslation();
  return (
    <Sheet
      visible={visible}
      onClose={onClose}
      keyboardAvoiding
      withHandle={false}
      footer={
        <>
          {pinned ? <View style={s.pinned}>{pinned}</View> : null}
          <SheetFormBar
            title={title}
            onCancel={onClose}
            onSave={onSave}
            cancelLabel={t("common.cancel")}
            saveLabel={saveLabel ?? t("common.save")}
            saving={saving}
            saveDisabled={saveDisabled}
          />
        </>
      }
    >
      <View style={s.body} testID={testID}>{children}</View>
    </Sheet>
  );
}

const s = StyleSheet.create({
  // The sheet's own drag strip is the room above the first field.
  body: { paddingHorizontal: Space.md, paddingBottom: Space.xs, gap: Space.sm },
  pinned: { paddingHorizontal: Space.md, paddingVertical: Space.xs },
});
