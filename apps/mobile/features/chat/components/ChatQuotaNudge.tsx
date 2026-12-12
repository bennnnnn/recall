import { Pressable, Text, View } from "react-native";
import Animated, { type SharedValue } from "react-native-reanimated";
import { Icon } from "@/ui/icons/Icon";
import { useTranslation } from "react-i18next";

import type { ChatScreenStyles } from "@/features/chat/components/chatScreenStyles";
import type { Theme } from "@/lib/theme/colors";
import { IconSize } from "@/ui/icons/sizes";
import { useBottomLiftStyle } from "@/ui/hooks/useBottomLiftStyle";
import { Space } from "@/lib/theme/space";
import { useReadingSides } from "@/hooks/useReadingWidth";

type Props = {
  styles: ChatScreenStyles;
  theme: Theme;
  bottomOffset: number;
  /** Rides the keyboard with the composer, frame by frame. */
  lift?: SharedValue<number>;
  /** "3 messages left" */
  label: string;
  /** None on a paid plan: it has nothing to upgrade to, and the banner only says why Send is off. */
  onUpgrade?: () => void;
  /** None while the day's messages are used up: the banner then stays, to say why Send is off. */
  onDismiss?: () => void;
  /** Its laid-out height: the chat keeps its newest row and the jump button clear of it. */
  onHeightChange?: (height: number) => void;
};

export function ChatQuotaNudge({
  styles: s,
  theme,
  bottomOffset,
  lift,
  label,
  onUpgrade,
  onDismiss,
  onHeightChange,
}: Props) {
  const { t } = useTranslation();
  const liftStyle = useBottomLiftStyle(lift);
  const sides = useReadingSides(Space.xs);
  const body = (
    <>
      <Icon name="zap" size={IconSize.xs} color={theme.primary} style={s.quotaNudgeIcon} />
      <Text style={s.quotaNudgeText}>{label}</Text>
    </>
  );

  return (
    <Animated.View
      style={[s.quotaNudge, sides, { bottom: bottomOffset }, lift ? liftStyle : null]}
      onLayout={onHeightChange ? (event) => onHeightChange(event.nativeEvent.layout.height) : undefined}
      testID="chat-quota-nudge"
    >
      {onUpgrade ? (
        <Pressable
          style={s.quotaNudgeBody}
          onPress={onUpgrade}
          accessibilityRole="button"
          accessibilityLabel={label}
          // "3 messages left" says what is left; the hint says what the tap does.
          accessibilityHint={t("chat.quota_nudge_cta")}
        >
          {body}
        </Pressable>
      ) : (
        // A paid plan's banner only says why Send is off: text, never a dimmed control.
        <View style={s.quotaNudgeBody} accessible accessibilityRole="text">{body}</View>
      )}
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
