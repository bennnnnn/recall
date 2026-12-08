import { useMemo, type ReactNode, type Ref } from "react";
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  Switch,
  Text,
  View,
  type AccessibilityActionEvent,
  type AccessibilityActionInfo,
  type GestureResponderEvent,
  type StyleProp,
  type TextProps,
  type ViewStyle,
  type HostInstance,
} from "react-native";

import { selection } from "@/lib/haptics";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";

import { Icon } from "../icons/Icon";
import type { IconName } from "../icons/names";
import { IconSize } from "../icons/sizes";

type Props = {
  title: string;
  /** Muted line under the title. */
  subtitle?: string;
  /** The row's current value, under the title (Settings style). */
  value?: string;
  /** A value on the right, as text or in a capsule (a to-do's date and time). */
  detail?: string;
  detailStyle?: "text" | "pill";
  icon?: IconName;
  /** Custom leading art (avatar, brand mark). Wins over `icon`. */
  leading?: ReactNode;
  iconColor?: string;
  /** What sits at the far right. A switch row passes `switchValue` instead. */
  accessory?: "chevron" | "check";
  /**
   * Makes the row one choice of several (a radio, with `onPress`): a check while it is the
   * one chosen, read as checked, and a selection haptic on a press. Put the rows in a view
   * with `accessibilityRole="radiogroup"`.
   */
  radioChecked?: boolean;
  /**
   * Buttons of the row's own at the far right (an archived chat's Unarchive and Delete),
   * in place of `accessory`. Give such a row no `onPress` and no `accessibilityLabel`: each button
   * is its own target, and a labelled row would read as one element that hides them.
   */
  trailing?: ReactNode;
  /** Makes the row a switch; the whole row toggles it. */
  switchValue?: boolean;
  onSwitchChange?: (next: boolean) => void;
  /** Shows a spinner at the right and blocks presses. */
  busy?: boolean;
  danger?: boolean;
  /** Indigo icon and title, for a row that invites an upgrade or a first step. */
  accent?: boolean;
  /** A medium-weight title, as the drawer sets its chat titles, for a row read as navigation. */
  strong?: boolean;
  disabled?: boolean;
  /** For a row that opens a popover: says whether it is open. */
  expanded?: boolean;
  onPress?: () => void;
  /** Gets the touch, so a Menu can open where the finger is. */
  onLongPress?: (event: GestureResponderEvent) => void;
  /**
   * `grouped`: a block in a ListGroup (Settings). `plain`: no background,
   * for sheets, pickers and detail pages.
   */
  appearance?: "grouped" | "plain";
  /** Indents a row that belongs to the one above it. */
  inset?: boolean;
  /** Caps the title and the lines under it (one line each for a file list). */
  numberOfLines?: number;
  /** Where a capped title is cut: `middle` keeps a file name's extension. */
  ellipsizeMode?: TextProps["ellipsizeMode"];
  accessibilityLabel?: string;
  accessibilityHint?: string;
  /** Screen-reader actions, e.g. what the row's long-press menu offers. */
  accessibilityActions?: AccessibilityActionInfo[];
  onAccessibilityAction?: (event: AccessibilityActionEvent) => void;
  style?: StyleProp<ViewStyle>;
  testID?: string;
  /** Lets a Menu or SelectMenu open from this row. */
  ref?: Ref<HostInstance>;
};

/**
 * The one list row: Settings, sheets, pickers and detail pages all use it,
 * so rows keep one height, one icon size and one set of trailing controls.
 */
export function ListRow({
  title,
  subtitle,
  value,
  detail,
  detailStyle = "text",
  icon,
  leading,
  iconColor,
  accessory, radioChecked,
  trailing,
  switchValue,
  onSwitchChange,
  busy = false,
  danger = false, accent = false, strong = false,
  disabled = false,
  expanded,
  onPress, onLongPress,
  appearance = "grouped",
  inset = false,
  numberOfLines,
  ellipsizeMode,
  accessibilityLabel,
  accessibilityHint,
  accessibilityActions,
  onAccessibilityAction,
  style,
  testID,
  ref,
}: Props) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const isSwitch = switchValue !== undefined;
  const radio = radioRow(radioChecked, accessory, onPress);
  const tint = danger ? theme.danger : accent ? theme.primary : undefined;
  const rowStyle = [
    s.row,
    appearance === "grouped" ? s.grouped : s.plain,
    inset && s.inset,
    style,
  ];
  const pressedStyle = appearance === "grouped" ? s.pressed : s.plainPressed;

  const body = (
    <>
      {leading || icon ? (
        <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
          {leading ??
            (icon ? (
              <Icon
                name={icon}
                size={appearance === "grouped" ? IconSize.md : IconSize.sm}
                color={iconColor ?? tint}
              />
            ) : null)}
        </View>
      ) : null}
      <View style={s.body}>
        <Text
          style={[s.title, strong && s.titleStrong, tint ? { color: tint } : null]}
          numberOfLines={numberOfLines}
          ellipsizeMode={ellipsizeMode}
        >
          {title}
        </Text>
        {value ? <Text style={s.secondary} numberOfLines={numberOfLines}>{value}</Text> : null}
        {subtitle ? <Text style={s.secondary} numberOfLines={numberOfLines}>{subtitle}</Text> : null}
      </View>
      {detail && !busy ? (
        <View style={detailStyle === "pill" ? s.pill : s.detailBox}>
          <Text style={detailStyle === "pill" ? s.pillText : s.detailText} numberOfLines={1}>
            {detail}
          </Text>
        </View>
      ) : null}
      <RowEnd
        busy={busy}
        switchValue={switchValue}
        onSwitchChange={onSwitchChange}
        disabled={disabled}
        trailing={trailing}
        accessory={radio.accessory}
      />
    </>
  );

  if (isSwitch) {
    if (busy) return <View style={rowStyle} testID={testID}>{body}</View>;
    return (
      <Pressable
        ref={ref}
        style={({ pressed }) => [...rowStyle, pressed && pressedStyle]}
        accessibilityRole="switch"
        accessibilityLabel={accessibilityLabel ?? title}
        accessibilityHint={accessibilityHint ?? subtitle}
        accessibilityState={{ checked: switchValue, disabled }}
        disabled={disabled}
        onPress={() => {
          selection();
          onSwitchChange?.(!switchValue);
        }}
        testID={testID}
      >
        {body}
      </Pressable>
    );
  }

  if (!onPress && !onLongPress) {
    return (
      <View
        ref={ref}
        style={rowStyle}
        accessible={accessibilityLabel ? true : undefined}
        accessibilityRole="text"
        accessibilityLabel={accessibilityLabel}
        accessibilityHint={accessibilityHint}
        testID={testID}
      >
        {body}
      </View>
    );
  }

  return (
    <Pressable
      ref={ref}
      style={({ pressed }) => [...rowStyle, pressed && pressedStyle]}
      onPress={radio.onPress}
      onLongPress={onLongPress}
      disabled={disabled || busy}
      accessibilityRole={radio.role}
      accessibilityLabel={accessibilityLabel}
      accessibilityHint={accessibilityHint}
      accessibilityState={{
        disabled: disabled || busy,
        busy,
        ...radio.state,
        ...(expanded === undefined ? null : { expanded }),
      }}
      accessibilityActions={accessibilityActions}
      onAccessibilityAction={onAccessibilityAction}
      testID={testID}
    >
      {body}
    </Pressable>
  );
}

/**
 * What a radio row (`radioChecked` set) changes on a pressable row: its role, its checked state,
 * its check while chosen and a selection haptic. Any other row keeps its button role, and a
 * row with a check reads as selected.
 */
function radioRow(
  radioChecked: boolean | undefined,
  accessory: Props["accessory"],
  onPress: (() => void) | undefined,
) {
  if (radioChecked === undefined) {
    return {
      role: "button" as const,
      state: accessory === "check" ? { selected: true } : null,
      accessory,
      onPress,
    };
  }
  return {
    role: "radio" as const,
    state: { checked: radioChecked },
    accessory: radioChecked ? ("check" as const) : undefined,
    onPress: onPress
      ? () => {
          selection();
          onPress();
        }
      : undefined,
  };
}

/** The row's far right: a spinner while busy, else its switch, own buttons or accessory. */
function RowEnd({
  busy,
  switchValue,
  onSwitchChange,
  disabled,
  trailing,
  accessory,
}: Pick<Props, "switchValue" | "onSwitchChange" | "trailing" | "accessory"> & {
  busy: boolean;
  disabled: boolean;
}) {
  const theme = useTheme();
  const isSwitch = switchValue !== undefined;
  if (busy) {
    return (
      <View
        accessible={isSwitch}
        accessibilityRole={isSwitch ? "progressbar" : undefined}
        accessibilityState={isSwitch ? { busy: true } : undefined}
        accessibilityElementsHidden={!isSwitch}
        importantForAccessibility={isSwitch ? "auto" : "no-hide-descendants"}
      >
        <ActivityIndicator size="small" color={theme.primary} />
      </View>
    );
  }
  if (isSwitch) {
    return (
      <Switch
        value={switchValue}
        disabled={disabled}
        thumbColor={theme.bg}
        trackColor={{ false: theme.switchOff, true: theme.primary }}
        // iOS draws the off track itself and ignores `trackColor.false`; this colours it.
        ios_backgroundColor={theme.switchOff}
        onValueChange={onSwitchChange}
        pointerEvents="none"
        importantForAccessibility="no-hide-descendants"
        accessibilityElementsHidden
      />
    );
  }
  // Pulled into the row's padding so touch-sized buttons' icons line up with a chevron's.
  if (trailing) return <View style={endStyles.trailing}>{trailing}</View>;
  if (accessory === "chevron") {
    return <Icon name="chevron-right" size={IconSize.xs} color={theme.textTertiary} />;
  }
  if (accessory === "check") return <Icon name="check" size={IconSize.sm} color={theme.primary} />;
  return null;
}

const endStyles = StyleSheet.create({
  trailing: { flexDirection: "row", alignItems: "center", marginRight: -Space.sm },
});

function makeStyles(t: Theme) {
  return StyleSheet.create({
    row: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.md,
    },
    grouped: {
      minHeight: Space.xl + Space.lg,
      paddingHorizontal: Space.md,
      paddingVertical: Space.sm,
      borderRadius: Radius.row,
      backgroundColor: t.settingsSurface,
    },
    plain: {
      minHeight: Space.minTouch,
      gap: Space.sm,
      borderRadius: Radius.md,
    },
    plainPressed: { backgroundColor: t.pressed },
    inset: { paddingLeft: Space.xl },
    pressed: { opacity: 0.65 },
    body: { flex: 1, gap: 2 },
    title: { ...Type.body, color: t.text },
    titleStrong: { ...Weight.medium },
    secondary: { ...Type.secondary, color: t.textSecondary },
    detailBox: { maxWidth: "52%" },
    detailText: { ...Type.secondary, color: t.textSecondary, textAlign: "right" },
    pill: {
      maxWidth: "52%",
      borderRadius: Radius.sm,
      backgroundColor: t.elevated,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: t.border,
      paddingHorizontal: Space.sm,
      paddingVertical: Space.xs,
    },
    pillText: { ...Type.secondary, color: t.text },
  });
}
