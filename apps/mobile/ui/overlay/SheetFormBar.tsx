import { useMemo } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";

import { tap } from "@/lib/haptics";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";

type Props = {
  title: string;
  onCancel: () => void;
  onSave: () => void;
  cancelLabel: string;
  saveLabel: string;
  saving?: boolean;
  /** Nothing to save yet: Save is off, Cancel is not. */
  saveDisabled?: boolean;
};

/** The row under a form popup's fields: Cancel, its title, Save (`FormSheet`). */
export function SheetFormBar({
  title,
  onCancel,
  onSave,
  cancelLabel,
  saveLabel,
  saving = false,
  saveDisabled = false,
}: Props) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);

  return (
    <View style={s.bar}>
      <Pressable
        onPress={() => {
          tap();
          onCancel();
        }}
        hitSlop={8}
        disabled={saving}
        accessible
        accessibilityRole="button"
        accessibilityLabel={cancelLabel}
        accessibilityState={{ disabled: saving }}
        testID="sheet-form-cancel"
        style={s.side}
      >
        <Text style={s.cancelText} numberOfLines={1}>
          {cancelLabel}
        </Text>
      </Pressable>
      <Text style={s.title} numberOfLines={1} accessibilityRole="header">
        {title}
      </Text>
      <Pressable
        onPress={() => {
          tap();
          onSave();
        }}
        hitSlop={8}
        disabled={saving || saveDisabled}
        accessible
        accessibilityRole="button"
        accessibilityLabel={saveLabel}
        accessibilityState={{ disabled: saving || saveDisabled, busy: saving }}
        testID="sheet-form-save"
        style={s.side}
      >
        {saving ? (
          <ActivityIndicator size="small" color={theme.primary} />
        ) : (
          <Text style={[s.saveText, saveDisabled && s.saveOff]} numberOfLines={1}>
            {saveLabel}
          </Text>
        )}
      </Pressable>
    </View>
  );
}

function makeStyles(C: Theme) {
  return StyleSheet.create({
    bar: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      paddingHorizontal: Space.md,
      minHeight: Space.minTouch + 8,
      gap: Space.sm,
    },
    side: {
      // minWidth (not fixed width) so long translations (e.g. German
      // "Abbrechen") grow the button instead of wrapping or clipping.
      minWidth: 64,
      flexShrink: 0,
      minHeight: Space.minTouch,
      justifyContent: "center",
    },
    title: {
      flex: 1,
      ...Type.navTitle,
      color: C.text,
      textAlign: "center",
    },
    cancelText: { ...Type.body, color: C.textSecondary },
    saveText: { ...Type.body, ...Weight.bold, color: C.primary, textAlign: "right" },
    saveOff: { opacity: 0.4 },
  });
}
