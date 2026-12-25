/**
 * Bottom-sheet editor for one text value: a profile field, custom instructions, a
 * memory. Matches ChatRenameSheet Sheet pattern. Closing it with changed text asks first.
 */
import { useMemo, useState } from "react";
import { StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { useCloseAfterDiscard } from "@/ui/overlay/useCloseAfterDiscard";
import { Sheet } from "@/ui/overlay/Sheet";
import { SheetFormHeader } from "@/ui/overlay/SheetFormHeader";
import { TextField } from "@/ui/controls/TextField";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";

type Props = {
  visible: boolean;
  title: string;
  value: string;
  onChangeText: (text: string) => void;
  onClose: () => void;
  onSave: () => void;
  hint?: string;
  placeholder?: string;
  maxLength?: number;
  multiline?: boolean;
  saving?: boolean;
};

export function FieldSheet({
  visible,
  title,
  value,
  onChangeText,
  onClose,
  onSave,
  hint,
  placeholder,
  maxLength,
  multiline = false,
  saving = false,
}: Props) {
  const theme = useTheme();
  const { t } = useTranslation();
  const s = useMemo(() => makeStyles(theme), [theme]);
  // The text it opened with, taken as it opens (the caller sets both in one tap).
  const [opening, setOpening] = useState({ visible, value });
  if (opening.visible !== visible) setOpening({ visible, value });

  const closeAfterDiscard = useCloseAfterDiscard();
  // A tap on the scrim, Back or Cancel threw away a typed paragraph without a word.
  const close = () => {
    if (saving) return;
    closeAfterDiscard(value.trim() !== opening.value.trim(), onClose);
  };

  return (
    <Sheet
      visible={visible}
      onClose={close}
      variant="bottom"
      keyboardAvoiding
      withHandle={false}
      contentContainerStyle={s.sheet}
    >
      <SheetFormHeader
        title={title}
        onCancel={close}
        onSave={onSave}
        cancelLabel={t("common.cancel")}
        saveLabel={t("common.save")}
        saving={saving}
      />
      <View style={s.body}>
        {hint ? <Text style={s.hint}>{hint}</Text> : null}
        <TextField
          value={value}
          onChangeText={onChangeText}
          autoFocus
          returnKeyType={multiline ? "default" : "done"}
          onSubmitEditing={multiline ? undefined : onSave}
          maxLength={maxLength}
          placeholder={placeholder}
          multiline={multiline}
          editable={!saving}
        />
      </View>
    </Sheet>
  );
}

function makeStyles(C: Theme) {
  return StyleSheet.create({
    sheet: {
      paddingHorizontal: 0,
      paddingTop: 0,
      backgroundColor: C.bg,
      borderTopLeftRadius: Radius.sheet,
      borderTopRightRadius: Radius.sheet,
    },
    body: { padding: Space.md, gap: Space.sm },
    hint: { ...Type.secondary, color: C.textSecondary },
  });
}
