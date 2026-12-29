/**
 * Bottom-sheet editor for one text value: a profile field, custom instructions, a
 * memory. Closing it with changed text asks first.
 */
import { useMemo, useState } from "react";
import { StyleSheet, Text } from "react-native";

import { useCloseAfterDiscard } from "@/ui/overlay/useCloseAfterDiscard";
import { FormSheet } from "@/ui/overlay/FormSheet";
import { TextField } from "@/ui/controls/TextField";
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
    <FormSheet visible={visible} title={title} onClose={close} onSave={onSave} saving={saving}>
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
    </FormSheet>
  );
}

function makeStyles(C: Theme) {
  return StyleSheet.create({ hint: { ...Type.secondary, color: C.textSecondary } });
}
