import { StyleSheet, Text } from "react-native";
import { useTranslation } from "react-i18next";

import { Space } from "@/lib/theme/space";
import { useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { useLiveAnnouncement } from "@/ui/hooks/useLiveAnnouncement";

const s = StyleSheet.create({
  // A list's header: the gap under it keeps the line off the first row.
  note: { marginTop: Space.md, marginBottom: Space.sm, paddingHorizontal: Space.xs },
});

/**
 * Over a list that still shows its last rows: the newest read failed. A plain line, no button:
 * the list reads again when the page gains focus and when the connection returns (`useFocusedList`).
 */
export function SettingsListRefreshFailed({ failed }: { failed: boolean }) {
  const theme = useTheme();
  const { t } = useTranslation();
  // Said when it appears: iOS announces it, Android reads the live region.
  useLiveAnnouncement(failed ? t("settings.list_refresh_failed") : null);
  if (!failed) return null;
  return (
    <Text accessibilityRole="alert" accessibilityLiveRegion="polite" style={[s.note, Type.secondary, { color: theme.danger }]}>
      {t("settings.list_refresh_failed")}
    </Text>
  );
}
