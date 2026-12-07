import { StyleSheet, Text } from "react-native";
import { useTranslation } from "react-i18next";

import { useNetwork } from "@/contexts/NetworkContext";
import { useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";
import { connectionLineKey } from "@/lib/network/connectionLine";

/**
 * The quiet line on a screen with no composer (sign-in) while the connection is down; it goes
 * by itself once it is back. The chat says the same in its composer's status line.
 */
export function ConnectionLine() {
  const { status } = useNetwork();
  const { t } = useTranslation();
  const theme = useTheme();
  const key = connectionLineKey(status);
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
