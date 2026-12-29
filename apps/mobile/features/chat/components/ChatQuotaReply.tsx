import { useMemo } from "react";
import { StyleSheet, Text, View } from "react-native";
import type { SharedValue } from "react-native-reanimated";
import { useTranslation } from "react-i18next";

import { useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";
import { Button } from "@/ui/controls/Button";
import { useLiveAnnouncement } from "@/ui/hooks/useLiveAnnouncement";
import { ChatKeyboardSpacer } from "@/features/chat/components/ChatKeyboardSpacer";
import { LastChatCard } from "@/features/chat/components/LastChatCard";
import { ChatOfflineFoot } from "@/features/chat/components/ChatOfflineFoot";
import type { OfflineFoot } from "@/features/chat/hooks/useOfflineRetry";

/**
 * The day's messages used up, said where the next reply would appear: a line in the chat, as
 * Raylem's own, with Upgrade on Free. Never a popup over the chat (the owner, 2026-12-14); the
 * "running low" banner stays a banner. It says when the messages come back, so a user who does
 * not upgrade knows they can return then.
 */
export function ChatQuotaReply({ label, onUpgrade }: { label: string; onUpgrade?: () => void }) {
  useLiveAnnouncement(label);
  const { t } = useTranslation();
  const theme = useTheme();
  return (
    <View style={styles.row} testID="chat-quota-reply" accessibilityLiveRegion="polite">
      <Text style={[styles.text, { color: theme.text }]} accessibilityRole="text">
        {label}
      </Text>
      {onUpgrade ? (
        <Button
          title={t("chat.quota_nudge_cta")}
          onPress={onUpgrade}
          size="sm"
          style={styles.upgrade}
          testID="chat-quota-reply-upgrade"
        />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  // An assistant reply's place: the bubble row's inset and the reading type.
  row: { marginVertical: Space.xs, paddingHorizontal: Space.md + Space.xs, alignItems: "flex-start" },
  text: { ...Type.reading },
  upgrade: { marginTop: Space.sm },
});

/** One element: the thread's memoized rows compare it. */
const HOME_FOOT = <LastChatCard />;

type FeetProps = {
  lift: SharedValue<number>;
  chrome: { quotaOut: boolean; quotaOutLabel: string; onQuotaUpgrade?: () => void; offlineFoot?: OfflineFoot | null };
  hasMessages: boolean;
};

/**
 * The thread's two feet: the list's footer (the keyboard's spacer) and an empty chat's home
 * foot (the last-chat card). An empty chat's quota reply is separate from its greeting,
 * which disappears while the composer has a draft. A message waiting for the connection, or a
 * tap it stopped, is said at the thread's end too (`ChatOfflineFoot`), before the quota line.
 */
export function useThreadFeet({ lift, chrome, hasMessages }: FeetProps) {
  const { quotaOut, quotaOutLabel, onQuotaUpgrade, offlineFoot } = chrome;
  const line = useMemo(() => {
    const offline = offlineFoot ? <ChatOfflineFoot foot={offlineFoot} /> : null;
    const quota = quotaOut ? <ChatQuotaReply label={quotaOutLabel} onUpgrade={onQuotaUpgrade} /> : null;
    return offline || quota ? <>{offline}{quota}</> : null;
  }, [offlineFoot, quotaOut, quotaOutLabel, onQuotaUpgrade]);
  const spacer = useMemo(() => <ChatKeyboardSpacer lift={lift} />, [lift]);
  const listFooter = useMemo(
    () => (line && hasMessages ? <>{line}{spacer}</> : spacer),
    [line, hasMessages, spacer],
  );
  // A message waiting to send is the chat's first message: the home's greeting goes, as it
  // does once one is sent.
  return { listFooter, homeFoot: HOME_FOOT, emptyReply: line, emptyHasMessage: Boolean(offlineFoot?.text) };
}
