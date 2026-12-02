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
   * that turns one thing on and off (a picker's No time), read as on or off.
   */
  accessibilityRole: "radio" | "tab" | "button" | "switch";
  /** A line icon before the words, in the words' ink. */
  icon?: IconName;
  /** Read in place of the words (a chip that shows only its value, "Today"). */
  accessibilityLabel?: string;
  /** Off, a grey fill with no outline: a switch not on yet (a calendar's No date). */
  muted?: boolean;
  /**
   * Tighter sides and height, its touch target kept by a slop: a row of many chips beside
   * other controls (the math keyboard's groups showed under three on a 375 pt screen).
   */
  compact?: boolean;
  testID?: string;
};

/** A compact chip's height; the slop brings its touch target back to `Space.minTouch`. */
const COMPACT_HEIGHT = 36;
const COMPACT_SLOP = (Space.minTouch - COMPACT_HEIGHT) / 2;

/** One filter chip for the whole app: one choice among several, as Library's and the math keyboard's. */
export function Chip({
  label, selected = false, onPress, accessibilityRole, icon, accessibilityLabel, muted = false, compact = false, testID,
}: Props) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const ink = selected ? theme.primary : theme.text;

  // A filter is a selection, like a segment: one tick when the choice changes. A button
  // opens something and a switch flips, so every press ticks.
  const press = () => {
    if (!selected || accessibilityRole === "button" || accessibilityRole === "switch") selection();
    onPress();
  };

  return (
    <Pressable
      onPress={press}
      style={({ pressed }) => [s.chip, compact && s.compact, icon && s.withIcon, muted && !selected && s.muted, selected && s.on, pressed && s.pressed]}
      hitSlop={compact ? COMPACT_SLOP : undefined}
      accessibilityRole={accessibilityRole === "tab" ? tabRole() : accessibilityRole}
      accessibilityLabel={accessibilityLabel ?? label}
      accessibilityState={
        accessibilityRole === "tab" ? { selected } : accessibilityRole === "button" ? undefined : { checked: selected }
      }
      testID={testID}
    >
      {icon ? <Icon name={icon} size={IconSize.xs} color={ink} /> : null}
      <Text style={[s.text, { color: ink }, selected && s.textOn]} numberOfLines={1}>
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
    compact: { minHeight: COMPACT_HEIGHT, paddingHorizontal: Space.sm, paddingVertical: Space.xxs },
    withIcon: { gap: Space.xxs, paddingLeft: Space.sm },
    muted: { backgroundColor: t.control, borderColor: t.control },
    on: { backgroundColor: t.primaryLight, borderColor: t.primary },
    pressed: { opacity: 0.72 },
    text: { ...Type.secondary, ...Weight.medium, flexShrink: 1 },
    textOn: { ...Weight.semibold },
  });
}
