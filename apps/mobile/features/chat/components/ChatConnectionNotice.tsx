import { StyleSheet, Text } from "react-native";
import Animated, { type SharedValue } from "react-native-reanimated";
import { useIsFocused } from "expo-router";
import { useTranslation } from "react-i18next";

import { useDrawerOpen } from "@/contexts/DrawerContext";
import { useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { DYNAMIC_TYPE_MAX, Type } from "@/lib/theme/type";
import { useBottomLiftStyle } from "@/ui/hooks/useBottomLiftStyle";
import { useLiveAnnouncement } from "@/ui/hooks/useLiveAnnouncement";

/**
 * While the connection is down, one plain grey line just above the composer ("No internet
 * connection", "Can't reach Raylem"), where the eye is when sending: never a popup, never inside
 * the composer, no pill (the owner, 2026-12-18; under the header it was "the wrong place"). It
 * rides the keyboard with the composer, goes by itself once the connection is back, and taps
 * pass through it. Its height is reported, so the list's newest row stays clear of it.
 */
export function ChatConnectionNotice({
  lineKey,
  bottomOffset,
  lift,
  onHeightChange,
}: {
  /** The line's i18n key (`connectionLineKey`). */
  lineKey: string;
  bottomOffset: number;
  lift?: SharedValue<number>;
  onHeightChange?: (height: number) => void;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  const liftStyle = useBottomLiftStyle(lift);
  // The chat stays mounted under Settings, Memory, To-do and Library, and the drawer covers
  // it: VoiceOver hears the line only from the chat the user is looking at.
  const focused = useIsFocused();
  const drawerOpen = useDrawerOpen();
  // VoiceOver hears it as it appears (the live region below is TalkBack's).
  useLiveAnnouncement(focused && !drawerOpen ? t(lineKey) : null);
  return (
    <Animated.View
      pointerEvents="none"
      style={[styles.row, { bottom: bottomOffset }, lift ? liftStyle : null]}
      onLayout={onHeightChange ? (event) => onHeightChange(event.nativeEvent.layout.height) : undefined}
    >
      <Text
        style={[styles.line, { color: theme.textSecondary }]}
        numberOfLines={1}
        maxFontSizeMultiplier={DYNAMIC_TYPE_MAX}
        accessibilityRole="text"
        accessibilityLiveRegion="polite"
        testID="chat-connection-notice"
      >
        {t(lineKey)}
      </Text>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  row: { position: "absolute", left: 0, right: 0, alignItems: "center", paddingHorizontal: Space.md },
  line: { ...Type.meta, textAlign: "center" },
});
