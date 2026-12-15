import Svg, { Rect } from "react-native-svg";
import { useTranslation } from "react-i18next";

import { useTheme } from "@/lib/theme/colors";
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

/** ChatGPT voice-mode glyph: four rounded vertical bars. */
function LiveTalkWaveformIcon({ size = 18, color }: { size?: number; color: string }) {
  const w = 2.2;
  const gap = 1.7;
  const bars = [8, 16, 12, 6];
  const total = bars.length * w + (bars.length - 1) * gap;
  const originX = (24 - total) / 2;
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24">
      {bars.map((h, i) => (
        <Rect
          key={i}
          x={originX + i * (w + gap)}
          y={(24 - h) / 2}
          width={w}
          height={h}
          rx={1.1}
          fill={color}
        />
      ))}
    </Svg>
  );
}

export function LiveTalkButton({ size, disabled, dimmed, onPress }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  // Held (offline, or a file still preparing): Send's held colours, so a held main action
  // never looks live; they say it, with no fade on top.
  const held = Boolean(disabled || dimmed);
  return (
    <ComposerVoiceButton
      size={size}
      disabled={disabled}
      dimmed={dimmed}
      fadeWhenHeld={false}
      onPress={onPress}
      accessibilityLabel={t("chat.live_talk_a11y")}
      testID="live-talk-button"
      surfaceTestID="live-talk-circle"
      // The accent, filled: with nothing typed it is the composer's main action, as Send is
      // once there is (the owner, 2026-12-14).
      surfaceStyle={{ borderRadius: size / 2, backgroundColor: held ? theme.border : theme.primary }}
    >
      <LiveTalkWaveformIcon size={IconSize.md} color={held ? theme.textTertiary : theme.onPrimary} />
    </ComposerVoiceButton>
  );
}
