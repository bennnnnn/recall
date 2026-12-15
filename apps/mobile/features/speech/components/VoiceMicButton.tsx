import { useTranslation } from "react-i18next";

import { useTheme } from "@/lib/theme/colors";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";

import { ComposerVoiceButton } from "./ComposerVoiceButton";

type Props = {
  /** The composer's control size: the button sits in its row. */
  size: number;
  disabled?: boolean;
  /** Looks off but still takes the tap (offline: the tap says why). */
  dimmed?: boolean;
  onPress: () => void;
};

/** The composer's mic: starts a take. During one, Send stands in its row (owner, 2026-12-05). */
export function VoiceMicButton({ size, disabled, dimmed, onPress }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  return (
    <ComposerVoiceButton
      size={size}
      disabled={disabled}
      dimmed={dimmed}
      onPress={onPress}
      accessibilityLabel={t("chat.voice_a11y")}
      accessibilityHint={t("chat.voice_start_hint")}
      accessibilityState={{ disabled: Boolean(disabled) }}
      surfaceTestID="voice-mic-surface"
    >
      <Icon name="mic" size={IconSize.md} color={theme.text} testID="voice-mic-icon" />
    </ComposerVoiceButton>
  );
}
