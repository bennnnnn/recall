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
  onChangeModel?: () => void;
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
  return kind === "model_unavailable" ? "cloud-off" : "alert-circle";
}

export function ChatInlineError({
  error,
  upgradeLabel,
  onUpgrade,
  onStop,
  onRetry,
  onChangeModel,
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
        onChangeModel={onChangeModel}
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

type ErrorActionProps = Pick<Props, "upgradeLabel" | "onUpgrade" | "onStop" | "onRetry" | "onChangeModel"> & {
  error: ResolvedChatError;
  styles: ReturnType<typeof makeStyles>;
};

/** The error's one action button, by its kind: Upgrade, Stop, Retry, Regenerate, Restore or Model. */
function ErrorAction({ error, styles: s, upgradeLabel, onUpgrade, onStop, onRetry, onChangeModel }: ErrorActionProps) {
  const { t } = useTranslation();
  return (
    <>
      {error.kind === "quota" && onUpgrade && upgradeLabel ? (
        <Pressable
          style={s.cta}
          onPress={onUpgrade}
          accessibilityRole="button"
          accessibilityLabel={upgradeLabel}
        >
          <Text style={s.ctaText}>{upgradeLabel}</Text>
        </Pressable>
      ) : null}
      {error.kind === "busy" && onStop ? (
        <Pressable
          style={s.cta}
          onPress={onStop}
          accessibilityRole="button"
          accessibilityLabel={t("chat.stop_a11y")}
          testID="chat-busy-stop"
        >
          <Text style={s.ctaText}>{t("chat.stop")}</Text>
        </Pressable>
      ) : null}
      {error.kind === "send_rejected" && onRetry ? (
        <Pressable
          style={s.cta}
          onPress={onRetry}
          accessibilityRole="button"
          accessibilityLabel={t("common.retry")}
          testID="chat-error-retry"
        >
          <Text style={s.ctaText}>{t("common.retry")}</Text>
        </Pressable>
      ) : null}
      {error.kind === "generic" && onRetry ? (
        <Pressable
          style={s.cta}
          onPress={onRetry}
          accessibilityRole="button"
          accessibilityLabel={t("chat.regenerate_a11y")}
          testID="chat-error-regenerate"
        >
          <Text style={s.ctaText}>{t("chat.regenerate")}</Text>
        </Pressable>
      ) : null}
      {error.kind === "attachment_rejected" && onRetry ? (
        <Pressable
          style={s.cta}
          onPress={onRetry}
          accessibilityRole="button"
          accessibilityLabel={t("chat.restore_draft")}
          testID="chat-error-restore"
        >
          <Text style={s.ctaText}>{t("chat.restore_draft")}</Text>
        </Pressable>
      ) : null}
      {error.kind === "model_unavailable" && onChangeModel ? (
        <Pressable
          style={s.cta}
          onPress={onChangeModel}
          accessibilityRole="button"
          accessibilityLabel={t("settings.model")}
          testID="chat-error-change-model"
        >
          <Text style={s.ctaText}>{t("settings.model")}</Text>
        </Pressable>
      ) : null}
    </>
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
