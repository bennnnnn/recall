import { useMemo } from "react";
import { StyleSheet, Text } from "react-native";

import { type Theme, useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { Type, Weight } from "@/lib/theme/type";

/**
 * A date group's heading in the drawer ("Today", "Yesterday"): sentence case, smaller and
 * lighter than the chat titles under it, with room above; every group after the first opens
 * on a hairline (the nav's own line sets off the first), so a heading reads as a heading,
 * not one more chat (owner, 2026-12-07).
 */
export function DrawerSectionHeading({ title, first }: { title: string; first: boolean }) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  return (
    <Text style={[s.title, first ? s.first : s.later]} accessibilityRole="header">
      {title}
    </Text>
  );
}

const makeStyles = (theme: Theme) =>
  StyleSheet.create({
    title: {
      ...Type.compact,
      ...Weight.semibold,
      color: theme.textSecondary,
      paddingHorizontal: Space.md,
      marginBottom: Space.xxs,
    },
    first: { marginTop: Space.md },
    later: {
      marginTop: Space.md,
      paddingTop: Space.md,
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: theme.border,
    },
  });
