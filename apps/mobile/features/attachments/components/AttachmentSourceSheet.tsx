import { useMemo } from "react";
import { StyleSheet } from "react-native";
import { useTranslation } from "react-i18next";

import { ListRow } from "@/ui/list/ListRow";
import { Sheet } from "@/ui/overlay/Sheet";
import { selection } from "@/lib/haptics";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";

export type AttachmentSource = "photo" | "file" | "math_keyboard";

type Props = {
  visible: boolean;
  onClose: () => void;
  onSelect: (source: AttachmentSource) => void;
  /** Lift above the bottom edge: the math keyboard's height, so the sheet covers the composer. */
  bottomOffset?: number;
};

/**
 * Math keyboard / photo / file picker — same floating Sheet chrome as chat actions. The
 * scanner is the composer's own icon, not a row here (owner, 2026-12-23): its Other tab is
 * the one camera, attaching a photo of any page without solving it.
 */
export function AttachmentSourceSheet({ visible, onClose, onSelect, bottomOffset }: Props) {
  const theme = useTheme();
  const { t } = useTranslation();
  const s = useMemo(() => makeStyles(theme), [theme]);

  const pick = (source: AttachmentSource) => {
    selection();
    onSelect(source);
  };

  return (
    <Sheet
      visible={visible}
      onClose={onClose}
      variant="bottom"
      withHandle
      floating
      embedded
      minBottomPadding={12}
      bottomOffset={bottomOffset}
      contentContainerStyle={s.panel}
    >
      <ListRow
        appearance="plain"
        icon="calculator"
        title={t("chat.math_keyboard_show")}
        onPress={() => pick("math_keyboard")}
        style={s.row}
      />
      <ListRow
        appearance="plain"
        icon="image"
        title={t("chat.attach_photo")}
        onPress={() => pick("photo")}
        style={s.row}
      />
      <ListRow
        appearance="plain"
        icon="file"
        title={t("chat.attach_file")}
        onPress={() => pick("file")}
        style={s.row}
      />
    </Sheet>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    panel: { backgroundColor: theme.elevated },
    row: { minHeight: Space.xl + Space.gutter, paddingHorizontal: Space.gutter },
  });
}
