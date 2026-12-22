import { useMemo } from "react";
import { StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { UserMessageContent } from "@/features/chat/components/UserMessageContent";

import type { OfflineFoot } from "@/features/chat/hooks/useOfflineRetry";
import type { Message } from "@/lib/api/types";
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
 * The waiting message is drawn as it will be sent (maths, markdown, the sent message's column).
 * VoiceOver hears it on the tap (`useOfflineRetry`), once; TalkBack reads the live region.
 */
export function ChatOfflineFoot({ foot }: { foot: OfflineFoot }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const { text } = foot;
  // The live region reaches TalkBack; VoiceOver hears the status line from here.
  useLiveAnnouncement(foot.statusKey ? t(foot.statusKey) : null);
  const message = useMemo(
    (): Message | null => (text ? { id: WAITING_ID, role: "user", content: text, model: null, created_at: "" } : null),
    [text],
  );
  return (
    <View style={styles.foot} testID="chat-offline-foot">
      {foot.statusKey ? (
        <Text accessibilityLiveRegion="polite" style={[styles.status, { color: theme.textSecondary }]}>
          {t(foot.statusKey)}
        </Text>
      ) : null}
      {message ? (
        <View style={styles.waiting} testID="chat-offline-waiting-text">
          <UserMessageContent message={message} />
          {foot.onCancel ? <IconButton name="close" onPress={foot.onCancel} accessibilityLabel={t("common.cancel")} /> : null}
          <Text style={[styles.status, { color: theme.textSecondary }]}>{t("chat.offline_waiting")}</Text>
        </View>
      ) : null}
      {foot.cardKey ? (
        <View
          style={[styles.card, { backgroundColor: theme.surface, borderColor: theme.border }]}
          accessibilityLiveRegion="polite"
        >
          <Icon name="cloud-off" color={theme.text} />
          <Text style={[styles.cardText, { color: theme.text }]} accessibilityRole="text" testID="chat-offline-card">
            {t(foot.cardKey)}
          </Text>
          <IconButton
            name="refresh"
            onPress={foot.onRetry}
            disabled={foot.checking}
            accessibilityLabel={t("common.try_again")}
            testID="chat-offline-retry"
          />
        </View>
      ) : null}
    </View>
  );
}

/** Its own list key: a collapsed long message keeps its state while it waits. */
const WAITING_ID = "offline-waiting";

const styles = StyleSheet.create({
  foot: { paddingHorizontal: Space.md, marginVertical: Space.xs, gap: Space.md },
  // The sent message's column (`MessageBubble` userColumn): it re-wraps nowhere when it goes out.
  waiting: { alignSelf: "flex-end", alignItems: "flex-end", maxWidth: "82%", gap: Space.xxs },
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
