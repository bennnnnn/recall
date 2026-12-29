import { useMemo } from "react";
import { Pressable, StyleSheet, Text } from "react-native";
import { useTranslation } from "react-i18next";

import { TextField } from "@/ui/controls/TextField";
import { FormSheet } from "@/ui/overlay/FormSheet";
import { EditableProfileAvatar } from "@/features/account/components/EditableProfileAvatar";
import { type useProfileEditor } from "@/features/account/hooks/useProfileEditor";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";

type Props = {
  editor: ReturnType<typeof useProfileEditor>;
  avatarUri?: string | null;
  token: string | null;
};

export function SettingsProfileSheet({ editor, avatarUri, token }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const busy = editor.saving || editor.picking;

  return (
    <FormSheet
      visible={editor.visible}
      title={t("settings.edit_profile")}
      onClose={editor.close}
      onSave={() => void editor.save()}
      saving={editor.saving}
      saveDisabled={editor.picking}
      testID="settings-profile-sheet"
    >
      <EditableProfileAvatar
        name={editor.name}
        uri={editor.photo?.localUri ?? (editor.photoRemoved ? null : avatarUri)}
        token={token}
        size={144}
        icon="camera"
        label={t("settings.change_photo")}
        onPress={() => void editor.choosePhoto()}
        disabled={busy}
        busy={editor.picking}
      />
      {editor.photo || (avatarUri && !editor.photoRemoved) ? (
        <Pressable
          onPress={editor.removePhoto}
          disabled={busy}
          accessibilityRole="button"
          accessibilityState={{ disabled: busy }}
          style={({ pressed }) => [s.removePhoto, pressed && s.pressed]}
        >
          <Text style={s.removePhotoText}>{t("settings.remove_photo")}</Text>
        </Pressable>
      ) : null}
      <TextField
        label={t("settings.name_label")}
        value={editor.name}
        onChangeText={editor.setName}
        editable={!busy}
        error={editor.error}
        maxLength={80}
        autoCapitalize="words"
        autoCorrect={false}
        spellCheck={false}
        autoFocus
        returnKeyType="done"
        onSubmitEditing={() => void editor.save()}
      />
    </FormSheet>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    removePhoto: { alignSelf: "center", minHeight: Space.minTouch, justifyContent: "center", paddingHorizontal: Space.lg },
    removePhotoText: { ...Type.body, color: theme.danger },
    pressed: { opacity: 0.65 },
  });
}
