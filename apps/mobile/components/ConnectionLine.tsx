import { StyleSheet, Text } from "react-native";
import { useTranslation } from "react-i18next";

import { useNetwork } from "@/contexts/NetworkContext";
import { useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";
import { connectionLineKey } from "@/lib/network/connectionLine";
import { useLiveAnnouncement } from "@/ui/hooks/useLiveAnnouncement";

/**
 * The quiet line on a screen with no composer (sign-in) while the connection is down; it goes
 * by itself once it is back. The chat shows nothing until the user tries (its offline card, `ChatOfflineFoot`).
 */
export function ConnectionLine() {
  const { status } = useNetwork();
  const { t } = useTranslation();
  const theme = useTheme();
  const key = connectionLineKey(status);
  // VoiceOver hears it as it appears (the live region below is TalkBack's).
  useLiveAnnouncement(key ? t(key) : null);
  if (!key) return null;
  return (
    <Text
      style={[styles.line, { color: theme.textSecondary }]}
      accessibilityRole="text"
      accessibilityLiveRegion="polite"
      testID="connection-line"
    >
      {t(key)}
    </Text>
  );
}

const styles = StyleSheet.create({
  line: { ...Type.meta, textAlign: "center", marginBottom: Space.sm },
});
