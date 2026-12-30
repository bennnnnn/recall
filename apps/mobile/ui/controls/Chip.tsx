import { useMemo } from "react";
import { Pressable, StyleSheet, Text } from "react-native";

import { selection } from "@/lib/haptics";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";

import { Icon } from "@/ui/icons/Icon";
import type { IconName } from "@/ui/icons/names";
import { IconSize } from "@/ui/icons/sizes";

import { tabRole } from "./a11yRoles";

type Props = {
  label: string;
  /** The current choice: indigo. */
  selected?: boolean;
  onPress: () => void;
  /**
   * `radio` when the choices exclude each other; `tab` for a row that switches what is shown
   * under it (in a `tablist`), read as a button on iOS (`tabRole`); `button` for a chip that
   * opens a choice (a new to-do's category), `selected` meaning a value is set; `switch` for a chip
   * that turns one thing on and off (a picker's No time), read as on or off; `checkbox` for one of
   * several picked together (a dislike's reasons), read as checked or not.
   */
  accessibilityRole: "radio" | "tab" | "button" | "switch" | "checkbox";
  /** A line icon before the words, in the words' ink. */
  icon?: IconName;
  /** Read in place of the words (a chip that shows only its value, "Today"). */
  accessibilityLabel?: string;
  /** Off, a grey fill with no outline: a switch not on yet (a calendar's No date). */
  muted?: boolean;
  /**
   * Tighter sides, the 44 pt height kept: a row of many chips beside other controls (the
   * math keyboard's groups showed under three on a 375 pt screen).
   */
  compact?: boolean;
  /**
   * Words that run onto a second line rather than end in "…": a chip alone in a wrapping
   * row, whose whole label must be read at large text (a dislike's reasons). Its corners are
   * a card's, so two lines make a rounded box, not an oval.
   */
  wrap?: boolean;
  /** The math keyboard's tabs, over its keys: the page's own colour, the open one the text's (black; white in dark mode), no outline and no accent (the owner, 2026-12-29). */
  onPage?: boolean;
  testID?: string;
};

/** One filter chip for the whole app: one choice among several, as Library's and the math keyboard's. */
export function Chip({
  label, selected = false, onPress, accessibilityRole, icon, accessibilityLabel, muted = false, compact = false, wrap = false, onPage = false,
  testID,
}: Props) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const ink = selected ? (onPage ? theme.bg : theme.primary) : theme.text;

  // A filter is a selection, like a segment: one tick when the choice changes. A button
  // opens something and a switch or checkbox flips, so every press ticks.
  const press = () => {
    if (!selected || (accessibilityRole !== "radio" && accessibilityRole !== "tab")) selection();
    onPress();
  };

  return (
    <Pressable
      onPress={press}
      style={({ pressed }) => [s.chip, compact && s.compact, wrap && s.wrap, onPage && s.onPage, icon && s.withIcon, muted && !selected && s.muted, selected && (onPage ? s.onPageSelected : s.on), pressed && s.pressed]}
      accessibilityRole={accessibilityRole === "tab" ? tabRole() : accessibilityRole}
      accessibilityLabel={accessibilityLabel ?? label}
      accessibilityState={
        accessibilityRole === "tab" ? { selected } : accessibilityRole === "button" ? undefined : { checked: selected }
      }
      testID={testID}
    >
      {icon ? <Icon name={icon} size={IconSize.xs} color={ink} /> : null}
      <Text style={[s.text, { color: ink }, selected && s.textOn]} numberOfLines={wrap ? undefined : 1}>
        {label}
      </Text>
    </Pressable>
  );
}

function makeStyles(t: Theme) {
  return StyleSheet.create({
    chip: {
      flexDirection: "row",
      alignItems: "center",
      maxWidth: "100%",
      // In a row with no room to spare, a chip gives way and its words end in "…".
      flexShrink: 1,
      borderRadius: Radius.full,
      minHeight: Space.minTouch,
      paddingHorizontal: Space.md,
      paddingVertical: Space.xs,
      backgroundColor: t.surface,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: t.border,
    },
    compact: { paddingHorizontal: Space.sm },
    // Two lines in a pill read as an oval: a wrapping chip is a rounded box (as ActionBanner).
    wrap: { borderRadius: Radius.card },
    withIcon: { gap: Space.xxs, paddingLeft: Space.sm },
    onPage: { backgroundColor: t.bg, borderWidth: 0 },
    onPageSelected: { backgroundColor: t.text },
    muted: { backgroundColor: t.control, borderColor: t.control },
    on: { backgroundColor: t.primaryLight, borderColor: t.primary },
    pressed: { opacity: 0.72 },
    text: { ...Type.secondary, ...Weight.medium, flexShrink: 1 },
    textOn: { ...Weight.semibold },
  });
}
