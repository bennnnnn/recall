import { useMemo, type ReactElement } from "react";
import { StyleSheet, Text, View } from "react-native";
import type { SharedValue } from "react-native-reanimated";
import { useTranslation } from "react-i18next";

import { useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";
import { Button } from "@/ui/controls/Button";
import { ChatKeyboardSpacer } from "@/features/chat/components/ChatKeyboardSpacer";

/**
 * The day's messages used up, said where the next reply would appear: a line in the chat, as
 * Raylem's own, with Upgrade on Free. Never a popup over the chat (the owner, 2026-12-14); the
 * "running low" banner stays a banner. It says when the messages come back, so a user who does
 * not upgrade knows they can return then.
 */
export function ChatQuotaReply({ label, onUpgrade }: { label: string; onUpgrade?: () => void }) {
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

/** The used-up line while the day is out, else nothing. */
export function useQuotaLine(chrome: {
  quotaOut: boolean;
  quotaOutLabel: string;
  onQuotaUpgrade?: () => void;
}): ReactElement | null {
  const { quotaOut, quotaOutLabel, onQuotaUpgrade } = chrome;
  return useMemo(
    () => (quotaOut ? <ChatQuotaReply label={quotaOutLabel} onUpgrade={onQuotaUpgrade} /> : null),
    [quotaOut, quotaOutLabel, onQuotaUpgrade],
  );
}

/** The thread's footer: the keyboard's spacer, under the used-up line when there is one. */
export function useChatListFooter(lift: SharedValue<number>, line: ReactElement | null): ReactElement {
  const spacer = useMemo(() => <ChatKeyboardSpacer lift={lift} />, [lift]);
  return useMemo(
    () =>
      line ? (
        <>
          {line}
          {spacer}
        </>
      ) : (
        spacer
      ),
    [line, spacer],
  );
}
