import { StyleSheet, Text, View } from "react-native";
import { useIsFocused } from "expo-router";
import { useTranslation } from "react-i18next";

import { useNetwork } from "@/contexts/NetworkContext";
import { useDrawerOpen } from "@/contexts/DrawerContext";
import { connectionLineKey } from "@/lib/network/connectionLine";
import { useTheme } from "@/lib/theme/colors";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { DYNAMIC_TYPE_MAX, Type } from "@/lib/theme/type";
import { useLiveAnnouncement } from "@/ui/hooks/useLiveAnnouncement";

/**
 * While the connection is down, a quiet line in the chat's body, under its header ("Can't reach
 * Raylem", "No internet"): never a popup, never inside the composer (the owner, 2026-12-14).
 * It goes by itself once the connection is back, and taps pass through it to the chat. Its one
 * line stops growing at `DYNAMIC_TYPE_MAX`, the size the list's room for it is worked out at
 * (`connectionNoticeSpace`).
 */
export function ChatConnectionNotice({ top }: { top: number }) {
  const { status } = useNetwork();
  const { t } = useTranslation();
  const theme = useTheme();
  // The chat stays mounted under Settings, Memory, To-do and Library, and the drawer covers
  // it: VoiceOver hears the line only from the chat the user is looking at.
  const focused = useIsFocused();
  const drawerOpen = useDrawerOpen();
  const seen = focused && !drawerOpen;
  const key = connectionLineKey(status);
  // VoiceOver hears it as it appears (the live region below is TalkBack's).
  useLiveAnnouncement(key && seen ? t(key) : null);
  if (!key) return null;
  return (
    <View pointerEvents="none" style={[styles.row, { top: top + Space.sm }]}>
      <Text
        style={[styles.line, { color: theme.textSecondary, backgroundColor: theme.surface }]}
        numberOfLines={1}
        maxFontSizeMultiplier={DYNAMIC_TYPE_MAX}
        accessibilityRole="text"
        accessibilityLiveRegion="polite"
        testID="chat-connection-notice"
      >
        {t(key)}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { position: "absolute", left: 0, right: 0, alignItems: "center", paddingHorizontal: Space.md },
  line: {
    ...Type.meta,
    textAlign: "center",
    paddingHorizontal: Space.md,
    paddingVertical: Space.xxs,
    borderRadius: Radius.lg,
    overflow: "hidden",
  },
});
