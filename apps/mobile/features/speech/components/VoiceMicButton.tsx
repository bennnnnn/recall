import type { Insets } from "react-native";
import { useTranslation } from "react-i18next";

import { useTheme } from "@/lib/theme/colors";
import { IconButton } from "@/ui/controls/IconButton";
import { IconSize } from "@/ui/icons/sizes";

type Props = {
  /** The composer's control size: the button sits in its row. */
  size: number;
  disabled?: boolean;
  /** Looks off but still takes the tap (offline: the tap says why). */
  dimmed?: boolean;
  onPress: () => void;
  /** The composer row's slop for it (none toward the scanner on its left). */
  hitSlop: Insets;
};

/** The composer's mic: starts a take. During one, Send stands in its row (owner, 2026-12-05). */
export function VoiceMicButton({ size, disabled, dimmed, onPress, hitSlop }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  return (
    <IconButton
      name="mic"
      size={IconSize.md}
      color={theme.text}
      onPress={onPress}
      disabled={disabled}
      dimmed={dimmed}
      hitSlop={hitSlop}
      // The row's size, no fill, as the scanner beside it.
      well={size}
      wellColor="transparent"
      accessibilityLabel={t("chat.voice_a11y")}
      accessibilityHint={t("chat.voice_start_hint")}
      testID="voice-mic-button"
    />
  );
}
