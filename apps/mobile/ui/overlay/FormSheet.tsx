import type { ReactNode } from "react";
import { StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { tap } from "@/lib/haptics";
import { useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { Button } from "@/ui/controls/Button";
import { IconButton } from "@/ui/controls/IconButton";
import { Space } from "@/lib/theme/space";

import { Sheet } from "./Sheet";
import { SheetFormBar } from "./SheetFormBar";

type Props = {
  /** A title and close button above the fields and one full-width action beneath. */
  layout?: "bar" | "stacked";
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
 * The default layout for a form: its fields first, then one row under them with
 * Cancel, its title and Save, in view above the keyboard.
 */
export function FormSheet({
  layout = "bar", visible, title, onClose, onSave, saveLabel, saving, saveDisabled, pinned, children, testID,
}: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const stacked = layout === "stacked";
  return (
    <Sheet
      visible={visible}
      onClose={onClose}
      keyboardAvoiding
      withHandle={stacked}
      contentContainerStyle={stacked ? { backgroundColor: theme.surface } : undefined}
      footer={
        <>
          {pinned ? <View style={s.pinned}>{pinned}</View> : null}
          {stacked ? (
            <View style={s.action}>
              <Button
                title={saveLabel ?? t("common.save")}
                onPress={() => {
                  tap();
                  onSave();
                }}
                size="lg"
                loading={saving}
                disabled={saveDisabled}
                testID="sheet-form-save"
              />
            </View>
          ) : (
            <SheetFormBar
              title={title}
              onCancel={onClose}
              onSave={onSave}
              cancelLabel={t("common.cancel")}
              saveLabel={saveLabel ?? t("common.save")}
              saving={saving}
              saveDisabled={saveDisabled}
            />
          )}
        </>
      }
    >
      <View style={s.body} testID={testID}>
        {stacked ? (
          <View style={s.header}>
            <Text accessibilityRole="header" style={[s.title, { color: theme.text }]}>{title}</Text>
            <IconButton
              name="close"
              well={Space.xl}
              color={theme.textSecondary}
              accessibilityLabel={t("common.close")}
              onPress={() => {
                tap();
                onClose();
              }}
              disabled={saving}
              testID="sheet-form-cancel"
            />
          </View>
        ) : null}
        {children}
      </View>
    </Sheet>
  );
}

const s = StyleSheet.create({
  // The sheet's own drag strip is the room above the first field.
  body: { paddingHorizontal: Space.md, paddingBottom: Space.xs, gap: Space.sm },
  header: { flexDirection: "row", alignItems: "center", gap: Space.sm, minHeight: Space.minTouch },
  title: { ...Type.h2, flex: 1 },
  action: { paddingHorizontal: Space.md, paddingVertical: Space.xs },
  pinned: { paddingHorizontal: Space.md, paddingVertical: Space.xs },
});
