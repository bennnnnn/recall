import { Pressable, Text } from "react-native";
import Animated, { type SharedValue } from "react-native-reanimated";
import { Icon } from "@/ui/icons/Icon";
import { useTranslation } from "react-i18next";

import type { ChatScreenStyles } from "@/features/chat/components/chatScreenStyles";
import type { Theme } from "@/lib/theme/colors";
import { IconSize } from "@/ui/icons/sizes";
import { useBottomLiftStyle } from "@/ui/hooks/useBottomLiftStyle";

type Props = {
  styles: ChatScreenStyles;
  theme: Theme;
  bottomOffset: number;
  /** Rides the keyboard with the composer, frame by frame. */
  lift?: SharedValue<number>;
  /** "3 of 10 free messages left today. Upgrade for more." */
  label: string;
  /** None on a paid plan: it has nothing to upgrade to, and the banner only says why Send is off. */
  onUpgrade?: () => void;
  /** None while the day's messages are used up: the banner then stays, to say why Send is off. */
  onDismiss?: () => void;
};

export function ChatQuotaNudge({
  styles: s,
  theme,
  bottomOffset,
  lift,
  label,
  onUpgrade,
  onDismiss,
}: Props) {
  const { t } = useTranslation();
  const liftStyle = useBottomLiftStyle(lift);

  return (
    <Animated.View style={[s.quotaNudge, { bottom: bottomOffset }, lift ? liftStyle : null]}>
      <Pressable style={s.quotaNudgeBody} onPress={onUpgrade} disabled={!onUpgrade} accessibilityRole={onUpgrade ? "button" : "text"}>
        <Icon
          name="zap"
          size={IconSize.xs}
          color={theme.primary}
          style={s.quotaNudgeIcon}
        />
        <Text style={s.quotaNudgeText}>
          {label}
        </Text>
      </Pressable>
      {onUpgrade ? (
        <Pressable style={s.quotaNudgeCta} onPress={onUpgrade} hitSlop={{ top: 10, bottom: 10 }} accessibilityRole="button">
          <Text style={s.quotaNudgeCtaText}>{t("chat.quota_nudge_cta")}</Text>
        </Pressable>
      ) : null}
      {onDismiss ? (
        <Pressable onPress={onDismiss} hitSlop={{ top: 10, bottom: 10, left: 8, right: 10 }} style={s.quotaNudgeClose} accessibilityRole="button" accessibilityLabel={t("common.cancel")}>
          <Icon name="close" size={IconSize.xs} color={theme.textTertiary} />
        </Pressable>
      ) : null}
    </Animated.View>
  );
}
