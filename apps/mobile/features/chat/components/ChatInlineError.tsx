import { useMemo } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import Animated, { type SharedValue } from "react-native-reanimated";
import { Icon } from "@/ui/icons/Icon";
import { useTranslation } from "react-i18next";

import type { ResolvedChatError } from "@/features/chat/model/errorMessage";
import { Radius } from "@/lib/theme/radius";
import { shadowElevated } from "@/lib/theme/shadow";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { Space } from "@/lib/theme/space";
import { IconSize } from "@/ui/icons/sizes";
import { useBottomLiftStyle } from "@/ui/hooks/useBottomLiftStyle";
import { useLiveAnnouncement } from "@/ui/hooks/useLiveAnnouncement";
import { useReadingSides } from "@/hooks/useReadingWidth";

type Props = {
  error: ResolvedChatError | null;
  upgradeLabel?: string;
  onUpgrade?: () => void;
  onStop?: () => void;
  onRetry?: () => void;
  onDismiss: () => void;
  bottom: number;
  /** Rides the keyboard with the composer, frame by frame. */
  lift?: SharedValue<number>;
  /** Its laid-out height: the chat keeps its newest row and the jump button clear of it. */
  onHeightChange?: (height: number) => void;
};

function errorIcon(kind: ResolvedChatError["kind"]) {
  if (kind === "quota") return "zap";
  if (kind === "busy" || kind === "send_rejected") return "hourglass";
  return "alert-circle";
}

export function ChatInlineError({
  error,
  upgradeLabel,
  onUpgrade,
  onStop,
  onRetry,
  onDismiss,
  bottom,
  lift,
  onHeightChange,
}: Props) {
  const sides = useReadingSides(Space.sm);
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const liftStyle = useBottomLiftStyle(lift);
  // A failed send is said as it appears: VoiceOver hears nothing of a live region.
  useLiveAnnouncement(error?.message);

  if (!error) return null;
  const iconName = errorIcon(error.kind);

  return (
    <Animated.View
      style={[s.wrap, sides, { bottom }, lift ? liftStyle : null]}
      onLayout={onHeightChange ? (event) => onHeightChange(event.nativeEvent.layout.height) : undefined}
      testID="chat-inline-error"
    >
      <View style={s.body} accessible accessibilityRole="alert" accessibilityLiveRegion="assertive">
        <Icon name={iconName} size={IconSize.xs} color={theme.warning} style={s.icon} />
        <Text style={s.text}>{error.message}</Text>
      </View>
      <ErrorAction
        error={error}
        styles={s}
        upgradeLabel={upgradeLabel}
        onUpgrade={onUpgrade}
        onStop={onStop}
        onRetry={onRetry}
      />
      <Pressable
        onPress={onDismiss}
        hitSlop={8}
        style={s.close}
        accessibilityRole="button"
        accessibilityLabel={t("chat.error_dismiss_a11y")}
      >
        <Icon name="close" size={IconSize.xs} color={theme.textTertiary} />
      </Pressable>
    </Animated.View>
  );
}

type ErrorActionProps = Pick<Props, "upgradeLabel" | "onUpgrade" | "onStop" | "onRetry"> & {
  error: ResolvedChatError;
  styles: ReturnType<typeof makeStyles>;
};

type Action = { label: string; spoken?: string; onPress: () => void; testID?: string };

/** The error's one action, by its kind: Upgrade, Stop, Retry, Regenerate or Restore. */
function useErrorAction({ error, upgradeLabel, onUpgrade, onStop, onRetry }: Omit<ErrorActionProps, "styles">): Action | null {
  const { t } = useTranslation();
  switch (error.kind) {
    case "quota":
      return onUpgrade && upgradeLabel ? { label: upgradeLabel, onPress: onUpgrade } : null;
    case "busy":
      return onStop
        ? { label: t("chat.stop"), spoken: t("chat.stop_a11y"), onPress: onStop, testID: "chat-busy-stop" }
        : null;
    case "send_rejected":
      return onRetry ? { label: t("common.retry"), onPress: onRetry, testID: "chat-error-retry" } : null;
    case "generic":
      return onRetry
        ? { label: t("chat.regenerate"), spoken: t("chat.regenerate_a11y"), onPress: onRetry, testID: "chat-error-regenerate" }
        : null;
    case "attachment_rejected":
      return onRetry ? { label: t("chat.restore_draft"), onPress: onRetry, testID: "chat-error-restore" } : null;
    default:
      return null;
  }
}

function ErrorAction({ styles: s, ...props }: ErrorActionProps) {
  const action = useErrorAction(props);
  if (!action) return null;
  return (
    <Pressable
      style={s.cta}
      onPress={action.onPress}
      accessibilityRole="button"
      accessibilityLabel={action.spoken ?? action.label}
      testID={action.testID}
    >
      <Text style={s.ctaText}>{action.label}</Text>
    </Pressable>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    wrap: {
      position: "absolute",
      left: 12,
      right: 12,
      flexDirection: "row",
      alignItems: "center",
      gap: Space.xs,
      backgroundColor: theme.surface,
      borderRadius: Radius.lg,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: theme.warning,
      paddingLeft: Space.sm,
      paddingRight: Space.xs,
      paddingVertical: Space.sm,
      ...shadowElevated(theme, "banner"),
      zIndex: 20,
    },
    body: { flex: 1, flexDirection: "row", alignItems: "flex-start", gap: Space.xs },
    icon: { marginTop: 1, flexShrink: 0 },
    text: { flex: 1, ...Type.compact, color: theme.text },
    cta: {
      backgroundColor: theme.primary,
      borderRadius: Radius.full,
      paddingHorizontal: Space.sm,
      paddingVertical: Space.xs,
      minHeight: Space.minTouch,
      justifyContent: "center",
      flexShrink: 0,
    },
    ctaText: { ...Type.caption, ...Weight.bold, color: theme.onPrimary },
    close: {
      width: Space.minTouch,
      height: Space.minTouch,
      alignItems: "center",
      justifyContent: "center",
      flexShrink: 0,
      marginVertical: -8,
      marginRight: -6,
    },
  });
}
