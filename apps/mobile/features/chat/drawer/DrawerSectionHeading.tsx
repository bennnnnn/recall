import { useMemo } from "react";
import { Pressable, StyleSheet, Text } from "react-native";
import { useTranslation } from "react-i18next";

import { tap } from "@/lib/haptics";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { Type, Weight } from "@/lib/theme/type";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";

/**
 * A date group's heading in the drawer ("Today", "Yesterday"): sentence case, smaller and
 * lighter than the chat titles under it, with room above; every group after the first opens
 * on a hairline (the nav's own line sets off the first), so a heading reads as a heading,
 * not one more chat (owner, 2026-12-07).
 */
export function DrawerSectionHeading({ title, first, opensOn, onOpenCalendar }: {
  title: string;
  first: boolean;
  /** A month's heading opens the calendar on this day, and carries its icon to say so. */
  opensOn?: Date;
  onOpenCalendar?: (day: Date) => void;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  // The same room with and without its tap (Select chats): no row jumps.
  const box = !first ? s.later : opensOn ? s.firstMonth : s.first;
  if (!opensOn || !onOpenCalendar) {
    return <Text style={[s.title, box]} accessibilityRole="header">{title}</Text>;
  }
  return (
    <Pressable
      style={({ pressed }) => [s.month, box, pressed && s.pressed]}
      onPress={() => {
        tap();
        onOpenCalendar(opensOn);
      }}
      // Still a heading to a screen reader, which moves by them; the hint says what a tap does.
      accessibilityRole="header"
      // Up over the room above it, below the last chat of the group before.
      hitSlop={{ top: Space.md, bottom: Space.sm }}
      accessibilityLabel={title}
      accessibilityHint={t("drawer.calendar_hint")}
    >
      <Text style={s.monthTitle}>{title}</Text>
      <Icon name="calendar" size={IconSize.xs} color={theme.textSecondary} />
    </Pressable>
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
    month: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.xs,
      paddingHorizontal: Space.md,
      marginBottom: Space.xxs,
    },
    // A long month at a large text size wraps, as the plain headings do.
    monthTitle: { flexShrink: 1, ...Type.compact, ...Weight.semibold, color: theme.textSecondary },
    pressed: { opacity: 0.72 },
    first: { marginTop: Space.md },
    // Its room is its own to tap: a list's cell takes no touch from outside it.
    firstMonth: { paddingTop: Space.md * 2 },
    later: {
      marginTop: Space.md,
      paddingTop: Space.md,
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: theme.border,
    },
  });
