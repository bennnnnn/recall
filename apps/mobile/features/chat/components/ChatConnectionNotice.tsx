import { StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { useNetwork } from "@/contexts/NetworkContext";
import { connectionLineKey } from "@/lib/network/connectionLine";
import { useTheme } from "@/lib/theme/colors";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";
import { useLiveAnnouncement } from "@/ui/hooks/useLiveAnnouncement";

/** The room the notice takes under the header: the list moves down by it while the notice
 * shows, so nothing at its top ("Load earlier", the first message) sits under it. */
export const CONNECTION_NOTICE_SPACE = Space.sm + Type.meta.lineHeight + 2 * Space.xxs + Space.xs;

/**
 * While the connection is down, a quiet line in the chat's body, under its header ("Can't reach
 * Raylem", "No internet"): never a popup, never inside the composer (the owner, 2026-12-14).
 * It goes by itself once the connection is back, and taps pass through it to the chat.
 */
export function ChatConnectionNotice({ top }: { top: number }) {
  const { status } = useNetwork();
  const { t } = useTranslation();
  const theme = useTheme();
  const key = connectionLineKey(status);
  // VoiceOver hears it as it appears (the live region below is TalkBack's).
  useLiveAnnouncement(key ? t(key) : null);
  if (!key) return null;
  return (
    <View pointerEvents="none" style={[styles.row, { top: top + Space.sm }]}>
      <Text
        style={[styles.line, { color: theme.textSecondary, backgroundColor: theme.surface }]}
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
  row: { position: "absolute", left: 0, right: 0, alignItems: "center" },
  line: {
    ...Type.meta,
    textAlign: "center",
    paddingHorizontal: Space.md,
    paddingVertical: Space.xxs,
    borderRadius: Radius.lg,
    overflow: "hidden",
  },
});
