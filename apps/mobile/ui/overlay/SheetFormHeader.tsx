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
};

/** Cancel / title / Save row for form Sheets (rename, settings, reminder, due). */
export function SheetFormHeader({
  title,
  onCancel,
  onSave,
  cancelLabel,
  saveLabel,
  saving = false,
}: Props) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);

  return (
    <View style={s.header}>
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
        testID="sheet-form-header-cancel"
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
        disabled={saving}
        accessible
        accessibilityRole="button"
        accessibilityLabel={saveLabel}
        accessibilityState={{ disabled: saving, busy: saving }}
        testID="sheet-form-header-save"
        style={s.side}
      >
        {saving ? (
          <ActivityIndicator size="small" color={theme.primary} />
        ) : (
          <Text style={s.saveText} numberOfLines={1}>
            {saveLabel}
          </Text>
        )}
      </Pressable>
    </View>
  );
}

function makeStyles(C: Theme) {
  return StyleSheet.create({
    header: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      paddingHorizontal: Space.md,
      minHeight: Space.minTouch + 8,
      borderBottomWidth: StyleSheet.hairlineWidth,
      borderBottomColor: C.border,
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
  });
}
