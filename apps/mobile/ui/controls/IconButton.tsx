import { useMemo, type ReactNode } from "react";
import { Pressable, StyleSheet, type Insets, type StyleProp, type ViewStyle } from "react-native";

import { Icon } from "../icons/Icon";
import type { IconName } from "../icons/names";
import { IconSize } from "../icons/sizes";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";

type Props = {
  name?: IconName;
  /** Custom drawing (e.g. a BrandMark) — overrides `name` when set. */
  icon?: ReactNode;
  onPress: () => void;
  accessibilityLabel: string;
  accessibilityHint?: string;
  size?: number;
  color?: string;
  /**
   * A filled round well of this diameter behind the icon, in the kit's `control` grey (or
   * `wellColor`): a round icon button set in a row of controls this size, as the composer's.
   * A well smaller than 44 pt keeps the 44 pt target through its hit slop.
   */
  well?: number;
  /** The well's fill where `control` would not show on the plane under it. */
  wellColor?: string;
  /** Greyed and inert, as a field's remove button is while its form saves. */
  disabled?: boolean;
  /** Greyed but still takes the tap (offline: the tap says why). */
  dimmed?: boolean;
  /** Set on a button that opens and closes something: a screen reader says which it is now. */
  expanded?: boolean;
  /** In place of the well's own slop: a row that gives none toward a neighbour. */
  hitSlop?: Insets;
  style?: StyleProp<ViewStyle>;
  testID?: string;
};

/** 44×44 hit target around a smaller outline icon. Prefer this over a
 *  one-off Pressable wrapping `Icon` for standalone chrome controls. */
export function IconButton({
  name,
  icon,
  onPress,
  accessibilityLabel,
  accessibilityHint,
  size = IconSize.sm,
  color,
  well,
  wellColor,
  disabled = false,
  dimmed = false,
  expanded,
  hitSlop,
  style,
  testID,
}: Props) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const wellStyle = useMemo<ViewStyle | null>(
    () =>
      well == null
        ? null
        : {
            width: well,
            height: well,
            minWidth: well,
            minHeight: well,
            borderRadius: well / 2,
            backgroundColor: wellColor ?? theme.control,
          },
    [well, wellColor, theme.control],
  );
  const slop = well == null ? undefined : Math.max(0, Math.ceil((Space.minTouch - well) / 2));

  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      hitSlop={hitSlop ?? slop}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityHint={accessibilityHint}
      accessibilityState={{ disabled, expanded }}
      testID={testID}
      style={({ pressed }) => [s.hit, wellStyle, pressed && !disabled && s.pressed, (disabled || dimmed) && s.disabled, style]}
    >
      {icon ?? (name ? <Icon name={name} size={size} color={color} /> : null)}
    </Pressable>
  );
}

function makeStyles(_theme: Theme) {
  return StyleSheet.create({
    hit: {
      minWidth: Space.minTouch,
      minHeight: Space.minTouch,
      alignItems: "center",
      justifyContent: "center",
    },
    pressed: { opacity: 0.7 },
    disabled: { opacity: 0.4 },
  });
}
