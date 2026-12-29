import { useTranslation } from "react-i18next";

import { FormSheet } from "@/ui/overlay/FormSheet";
import { TextField } from "@/ui/controls/TextField";

type Props = {
  visible: boolean;
  value: string;
  onChangeText: (text: string) => void;
  onClose: () => void;
  onSave: () => void;
};

export function ChatRenameSheet({ visible, value, onChangeText, onClose, onSave }: Props) {
  const { t } = useTranslation();
  return (
    <FormSheet visible={visible} title={t("chat.rename_title")} onClose={onClose} onSave={onSave}>
      <TextField
        value={value}
        onChangeText={onChangeText}
        autoFocus
        returnKeyType="done"
        onSubmitEditing={onSave}
        maxLength={80}
      />
    </FormSheet>
  );
}
