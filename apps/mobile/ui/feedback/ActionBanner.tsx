import { useEffect, useMemo, useRef } from "react";
import { Pressable, StyleSheet, Text, View, type ViewStyle } from "react-native";
import Animated, {
  runOnJS,
  type SharedValue,
  useAnimatedStyle,
  useSharedValue,
  withSpring,
  withTiming,
} from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Icon } from "../icons/Icon";
import { ACTION_BANNER_MS, ACTION_BANNER_WITH_ACTION_MS } from "@/lib/feedbackTiming";
import type { IconName } from "../icons/names";
import { Layer } from "@/lib/theme/layer";
import { Motion, useReduceMotion } from "@/lib/theme/motion";
import { Radius } from "@/lib/theme/radius";
import { shadowElevated } from "@/lib/theme/shadow";
import { darkTheme, lightTheme, Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { Space } from "@/lib/theme/space";
import { IconSize } from "../icons/sizes";
import { useBottomLiftStyle } from "../hooks/useBottomLiftStyle";
import { useLiveAnnouncement } from "../hooks/useLiveAnnouncement";

type Props = {
  message: string | null;
  icon?: IconName;
  tone?: ActionFeedbackTone;
  /** One button on the toast (Retry): pressing it closes the toast and runs `onPress`. */
  action?: { label: string; onPress: () => void };
  /** `media`: a white pill with black ink, for a toast over a photo viewer's black stage. */
  appearance?: ActionBannerAppearance;
  onDismiss: () => void;
  bottomOffset?: number;
  /** Moves the toast up by this much (pt) on the UI thread, e.g. with a keyboard-lifted composer. */
  lift?: SharedValue<number>;
};

export type ActionFeedbackTone = "success" | "info" | "warning" | "error";
export type ActionBannerAppearance = "default" | "media";

export function ActionBanner({
  message,
  icon = "check-circle-filled",
  tone = "success",
  action,
  appearance = "default",
  onDismiss,
  bottomOffset = 24,
  lift,
}: Props) {
  const insets = useSafeAreaInsets();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme, appearance), [theme, appearance]);
  const reduceMotion = useReduceMotion();
  const opacity = useSharedValue(0);
  const translateY = useSharedValue(24);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const hasAction = Boolean(action);

  useLiveAnnouncement(message);

  useEffect(() => {
    if (!message) return;

    opacity.value = reduceMotion ? 1 : 0;
    translateY.value = reduceMotion ? 0 : 24;
    if (!reduceMotion) {
      opacity.value = withTiming(1, { duration: Motion.duration.snappy });
      translateY.value = withSpring(0, { damping: 14, stiffness: 140 });
    }

    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => {
      if (reduceMotion) {
        onDismiss();
        return;
      }
      opacity.value = withTiming(0, { duration: Motion.duration.snappy }, (finished) => {
        if (finished) runOnJS(onDismiss)();
      });
      translateY.value = withTiming(16, { duration: Motion.duration.snappy });
    }, hasAction ? ACTION_BANNER_WITH_ACTION_MS : ACTION_BANNER_MS[tone]);

    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, [hasAction, message, onDismiss, opacity, reduceMotion, tone, translateY]);

  const bannerStyle = useAnimatedStyle(() => ({
    opacity: opacity.value,
    transform: [{ translateY: translateY.value }],
  }));
  const liftStyle = useBottomLiftStyle(lift);

  if (!message) return null;

  return (
    <Animated.View
      testID="action-banner-host"
      style={[s.host, lift ? liftStyle : null]}
      pointerEvents="box-none"
    >
      <Animated.View
        style={[
          s.wrap,
          {
            bottom: insets.bottom + bottomOffset,
          },
          bannerStyle,
        ]}
        pointerEvents="box-none"
      >
        <ToastBody
          message={message}
          icon={icon}
          tone={tone}
          action={action}
          styles={s}
          onDismiss={onDismiss}
        />
      </Animated.View>
    </Animated.View>
  );
}

type ToastBodyProps = {
  message: string;
  icon: IconName;
  tone: ActionFeedbackTone;
  action?: Props["action"];
  styles: ReturnType<typeof makeStyles>;
  onDismiss: () => void;
};

/** The toast itself: its message, and the one button beside it when it has one. */
function ToastBody({ message, icon, tone, action, styles: s, onDismiss }: ToastBodyProps) {
  const theme = useTheme();
  const iconColor =
    tone === "error"
      ? s.errorText.color
      : tone === "warning"
        ? theme.warning
        : tone === "info"
          ? theme.primary
          : theme.success;
  const liveRegion = tone === "error" || tone === "warning" ? "assertive" : "polite";
  const renderMessage = (style: ViewStyle) => (
    <Pressable
      style={style}
      onPress={onDismiss}
      accessibilityRole="alert"
      accessibilityLiveRegion={liveRegion}
      accessibilityLabel={message}
    >
      <Icon name={icon} size={IconSize.sm} color={iconColor} />
      {/* Never cut: at the largest text sizes a toast takes the lines it needs. */}
      <Text style={[s.text, tone === "error" && s.errorText]}>{message}</Text>
    </Pressable>
  );
  if (!action) return renderMessage(s.toast);
  // The button is its own element beside the message: inside the message's pressable a
  // screen reader would read the toast as one element and never reach the button.
  return (
    <View style={s.toast}>
      {renderMessage(s.message)}
      <Pressable
        style={s.action}
        onPress={() => {
          onDismiss();
          action.onPress();
        }}
        hitSlop={Space.sm}
        accessibilityRole="button"
        accessibilityLabel={action.label}
      >
        <Text style={s.actionText}>{action.label}</Text>
      </Pressable>
    </View>
  );
}

function makeStyles(theme: Theme, appearance: ActionBannerAppearance) {
  const media = appearance === "media";
  // A dark toast vanishes on a black viewer; over media it is always the white pill.
  const toastBg = media ? theme.onMedia : theme.isDark ? theme.surfaceAlt : theme.text;
  const toastText = media ? theme.mediaScrim : theme.isDark ? theme.text : theme.onPrimary;

  return StyleSheet.create({
    host: {
      position: "absolute",
      top: 0,
      right: 0,
      bottom: 0,
      left: 0,
      zIndex: Layer.toast,
      elevation: Layer.toast,
    },
    wrap: {
      position: "absolute",
      left: 24,
      right: 24,
      alignItems: "center",
    },
    toast: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.xs,
      backgroundColor: toastBg,
      // A pill on one line; a rounded box, not an oval, when the words wrap.
      borderRadius: Radius.card,
      paddingHorizontal: Space.gutter,
      paddingVertical: Space.sm,
      maxWidth: 340,
      borderWidth: theme.isDark && !media ? StyleSheet.hairlineWidth : 0,
      borderColor: theme.border,
      ...shadowElevated(theme, "toast"),
    },
    text: {
      flexShrink: 1,
      ...Type.callout,
      color: toastText,
      textAlign: "center",
    },
    // An error is said in red (owner, 2026-12-29): the shade that reads on the toast's own fill.
    errorText: { color: media ? lightTheme.danger : darkTheme.danger },
    message: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.xs,
      flexShrink: 1,
    },
    action: {
      paddingHorizontal: Space.xs,
      paddingVertical: Space.xxs,
    },
    actionText: {
      ...Type.callout,
      ...Weight.semibold,
      color: toastText,
      textDecorationLine: "underline",
    },
  });
}
