import { StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import type { OfflineFoot } from "@/features/chat/hooks/useOfflineRetry";
import { useTheme } from "@/lib/theme/colors";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";
import { IconButton } from "@/ui/controls/IconButton";
import { Icon } from "@/ui/icons/Icon";
import { useLiveAnnouncement } from "@/ui/hooks/useLiveAnnouncement";

/**
 * What the connection stopped, said in the thread where the reply would appear (the owner,
 * 2026-12-18, after ChatGPT): the message waiting to send, "Waiting to send" under it, and a
 * card saying why ("Looks like you're offline…", or Raylem not answering) with Retry. Nothing
 * shows until the user tries; it goes once the message is sent or the connection is back.
 */
export function ChatOfflineFoot({ foot }: { foot: OfflineFoot }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const why = t(foot.lineKey === "common.no_internet" ? "chat.offline_card" : "chat.unreachable_card");
  useLiveAnnouncement(why);
  return (
    <View style={styles.foot} testID="chat-offline-foot">
      {foot.text ? (
        <View style={styles.waiting}>
          <View style={[styles.bubble, { backgroundColor: theme.userBubble }]}>
            <Text style={[styles.bubbleText, { color: theme.userText }]} testID="chat-offline-waiting-text">
              {foot.text}
            </Text>
          </View>
          <Text style={[styles.status, { color: theme.textSecondary }]}>{t("chat.offline_waiting")}</Text>
        </View>
      ) : null}
      <View
        style={[styles.card, { backgroundColor: theme.surface, borderColor: theme.border }]}
        accessibilityLiveRegion="polite"
      >
        <Icon name="cloud-off" color={theme.text} />
        <Text style={[styles.cardText, { color: theme.text }]} accessibilityRole="text" testID="chat-offline-card">
          {why}
        </Text>
        <IconButton
          name="refresh"
          onPress={foot.onRetry}
          disabled={foot.checking}
          accessibilityLabel={t("common.try_again")}
          testID="chat-offline-retry"
        />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  foot: { paddingHorizontal: Space.md, marginVertical: Space.xs, gap: Space.md },
  waiting: { alignItems: "flex-end", gap: Space.xxs },
  bubble: { maxWidth: "88%", borderRadius: Radius.bubble, paddingHorizontal: Space.sm, paddingVertical: Space.xs },
  bubbleText: { ...Type.reading },
  status: { ...Type.meta },
  card: {
    flexDirection: "row",
    alignItems: "center",
    gap: Space.sm,
    borderWidth: StyleSheet.hairlineWidth,
    borderRadius: Radius.lg,
    paddingLeft: Space.md,
    paddingRight: Space.xs,
    paddingVertical: Space.sm,
  },
  cardText: { ...Type.body, flex: 1 },
});
