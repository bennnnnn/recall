import { useEffect, useMemo, useRef, type ReactNode } from "react";
import {
  AccessibilityInfo,
  findNodeHandle,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  useWindowDimensions,
  View,
  type HostInstance,
} from "react-native";
import Animated, { useAnimatedStyle } from "react-native-reanimated";

import { tap } from "@/lib/haptics";
import { Radius } from "@/lib/theme/radius";
import { shadowOverlay } from "@/lib/theme/shadow";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";

import { useKeyboardHeight } from "../hooks/useKeyboardHeight";
import { useWindowInsets } from "../hooks/useWindowInsets";
import { Overlay, useOverlayProgress } from "./Overlay";

type DialogActionStyle = "default" | "cancel" | "destructive" | "primary";

export type DialogAction = {
  label: string;
  onPress?: () => void;
  style?: DialogActionStyle;
  /** Greyed out and inert (e.g. OK while a typed time is invalid). */
  disabled?: boolean;
  testID?: string;
};

type Props = {
  visible: boolean;
  title: string;
  message?: string;
  /** Extra content between the message and the buttons (pickers use this). */
  children?: ReactNode;
  /** Buttons, left to right. Omit for a dialog whose content has its own. */
  actions?: DialogAction[];
  /** Shown at the start of the button row (the time picker's keyboard toggle). */
  footerStart?: ReactNode;
  /** `label` is the pickers' small "Select time" heading. */
  titleVariant?: "title" | "label";
  /** Lift the card above the keyboard (dialogs with a text field). */
  avoidKeyboard?: boolean;
  /** A tall card with no text field or scroller of its own: on a short window it stays within it,
   * and what is between its title and buttons scrolls. */
  scrolls?: boolean;
  /** Scrim tap / Android back. */
  onClose: () => void;
  /** Content width. Defaults to 340 (narrower on small screens). */
  width?: number;
  testID?: string;
};

const DIALOG_WIDTH = 340;

/**
 * Centered card for decisions and messages: title, message, right-aligned
 * text buttons (Cancel · OK, like the Android clock picker). Destructive
 * buttons are red. Pressing a button runs it, then closes the dialog.
 */
export function Dialog(props: Props) {
  return (
    <Overlay
      visible={props.visible}
      onRequestClose={props.onClose}
      scrim="dim"
      testID={props.testID}
    >
      <DialogCard {...props} />
    </Overlay>
  );
}

/** The space left around the card: the keyboard's under a text field, and the status and
 * navigation bars' for a card that scrolls, which may fill the window. */
function useCardRoom(avoidKeyboard: boolean, scrolls: boolean) {
  const keyboard = useKeyboardHeight(avoidKeyboard);
  const { top, bottom } = useWindowInsets();
  return {
    paddingTop: Space.lg + (scrolls ? top : 0),
    paddingBottom: Space.lg + Math.max(scrolls ? bottom : 0, keyboard),
  };
}

function DialogCard({
  visible,
  title,
  message,
  children,
  actions = [],
  footerStart,
  titleVariant = "title",
  avoidKeyboard = false,
  scrolls = false,
  onClose,
  width = DIALOG_WIDTH,
}: Props) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const progress = useOverlayProgress();
  const screen = useWindowDimensions();
  const room = useCardRoom(visible && avoidKeyboard, scrolls);
  const titleRef = useRef<HostInstance>(null);
  const cardWidth = Math.min(width, screen.width - Space.lg * 2);
  const stacked =
    actions.length > 2 || actions.some((action) => action.label.length > 18);

  useEffect(() => {
    if (!visible) return;
    const frame = requestAnimationFrame(() => {
      const tag = findNodeHandle(titleRef.current);
      if (tag != null) AccessibilityInfo.setAccessibilityFocus(tag);
    });
    return () => cancelAnimationFrame(frame);
  }, [visible]);

  const cardStyle = useAnimatedStyle(() => {
    const p = Math.max(0, progress.value);
    return {
      opacity: Math.min(1, p),
      transform: [{ scale: 0.94 + 0.06 * p }],
    };
  });

  return (
    <View
      style={[s.center, room]}
      pointerEvents="box-none"
      testID="app-dialog-frame"
    >
      <Animated.View
        style={[s.card, scrolls && s.cardWithin, { width: cardWidth }, cardStyle]}
        accessibilityViewIsModal
        onAccessibilityEscape={onClose}
        accessibilityRole={"alert" as const}
      >
        <Text
          ref={titleRef}
          style={titleVariant === "label" ? s.titleLabel : s.title}
          accessibilityRole="header"
        >
          {title}
        </Text>
        {message ? <Text style={s.message}>{message}</Text> : null}
        {scrolls ? <ScrollingBody styles={s}>{children}</ScrollingBody> : children}
        {actions.length > 0 || footerStart ? (
          <View style={[s.footer, stacked && s.footerStacked]}>
            {footerStart ? <View style={s.footerStart}>{footerStart}</View> : null}
            <View style={[s.actions, stacked && s.actionsStacked]}>
              {actions.map((action) => (
                <Pressable
                  key={action.label}
                  style={({ pressed }) => [s.button, pressed && s.buttonPressed]}
                  onPress={() => {
                    tap();
                    action.onPress?.();
                    onClose();
                  }}
                  disabled={action.disabled}
                  accessibilityRole="button"
                  accessibilityLabel={action.label}
                  accessibilityState={action.disabled ? { disabled: true } : undefined}
                  testID={action.testID}
                >
                  <Text
                    style={[
                      s.buttonText,
                      action.style === "cancel" && s.buttonTextCancel,
                      action.style === "destructive" && s.buttonTextDestructive,
                      action.disabled && s.buttonTextDisabled,
                    ]}
                  >
                    {action.label}
                  </Text>
                </Pressable>
              ))}
            </View>
          </View>
        ) : null}
      </Animated.View>
    </View>
  );
}

function ScrollingBody({ styles: s, children }: { styles: ReturnType<typeof makeStyles>; children: ReactNode }) {
  return (
    <ScrollView
      style={s.scroll}
      contentContainerStyle={s.scrolled}
      alwaysBounceVertical={false}
      keyboardShouldPersistTaps="handled"
      testID="app-dialog-scroll"
    >
      {children}
    </ScrollView>
  );
}

function makeStyles(t: Theme) {
  return StyleSheet.create({
    center: {
      ...StyleSheet.absoluteFill,
      alignItems: "center",
      justifyContent: "center",
      padding: Space.lg,
    },
    card: {
      backgroundColor: t.elevated,
      borderRadius: Radius.dialog,
      borderWidth: t.isDark ? StyleSheet.hairlineWidth : 0,
      borderColor: t.separator,
      paddingTop: Space.lg,
      paddingHorizontal: Space.lg,
      paddingBottom: Space.sm,
      gap: Space.xs,
      ...shadowOverlay(t),
    },
    cardWithin: { maxHeight: "100%" },
    // To the card's edges: a rule or a button that reaches past the text is not cut there.
    scroll: { flexGrow: 0, flexShrink: 1, marginHorizontal: -Space.lg },
    scrolled: { gap: Space.xs, paddingHorizontal: Space.lg },
    title: {
      ...Type.title,
      color: t.text,
    },
    titleLabel: {
      ...Type.label,
      color: t.textSecondary,
    },
    message: {
      ...Type.body,
      color: t.textSecondary,
    },
    footer: {
      flexDirection: "row",
      alignItems: "center",
      marginTop: Space.sm,
      marginRight: -Space.sm,
    },
    footerStacked: { alignItems: "flex-end" },
    footerStart: { flex: 1, alignItems: "flex-start", marginLeft: -Space.sm },
    actions: {
      flex: 1,
      flexDirection: "row",
      justifyContent: "flex-end",
      flexWrap: "wrap",
      gap: Space.xxs,
    },
    actionsStacked: {
      flexDirection: "column",
      alignItems: "flex-end",
    },
    button: {
      minHeight: Space.minTouch,
      paddingHorizontal: Space.sm,
      borderRadius: Radius.full,
      alignItems: "center",
      justifyContent: "center",
    },
    buttonPressed: { backgroundColor: t.pressed },
    buttonText: {
      ...Type.body,
      ...Weight.semibold,
      color: t.primary,
    },
    buttonTextCancel: { color: t.textSecondary },
    buttonTextDestructive: { color: t.danger },
    buttonTextDisabled: { color: t.textDisabled },
  });
}
