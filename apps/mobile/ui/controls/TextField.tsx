import { useMemo, useState, type Ref } from "react";
import { useTranslation } from "react-i18next";
import {
  StyleSheet,
  Text,
  TextInput,
  useWindowDimensions,
  View,
  type StyleProp,
  type TextInputProps,
  type ViewStyle,
  type TextInputInstance,
} from "react-native";

import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";

import { useLiveAnnouncement } from "../hooks/useLiveAnnouncement";
import { HEADER_BUTTON_SIZE, HeaderButton } from "./HeaderButton";

/** One placeholder ink for every field (`theme.placeholder`), so a caller cannot pass its own. */
type Props = Omit<TextInputProps, "style" | "placeholderTextColor"> & {
  /** Shown above the box. */
  label?: string;
  /** Muted line under the box. */
  helper?: string;
  /** Replaces the helper in red and turns the border red. */
  error?: string | null;
  /** Layout for the whole field (label, box, helper). */
  style?: StyleProp<ViewStyle>;
  /**
   * Multiline only: the box stops growing at this many lines, at the reader's text size, and
   * scrolls inside, so a long paste never pushes what sits under it (a sheet's Submit) out of
   * view.
   */
  maxLines?: number;
  /** Multiline only: starts one line tall, not four. */
  startsShort?: boolean;
  ref?: Ref<TextInputInstance>;
};

/**
 * The app's text box: one height, one corner, one border that turns indigo
 * while typing and red on an error. Multiline fields grow from four lines,
 * or from one (`startsShort`). A password (`secureTextEntry`) has an eye that shows it.
 */
export function TextField({
  label,
  helper,
  error,
  style,
  multiline,
  maxLines,
  startsShort,
  onFocus,
  onBlur,
  accessibilityLabel,
  secureTextEntry = false,
  ref,
  ...input
}: Props) {
  const theme = useTheme();
  const { t } = useTranslation();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const [focused, setFocused] = useState(false);
  const [shown, setShown] = useState(false);
  const { fontScale } = useWindowDimensions();
  const note = error || helper;
  useLiveAnnouncement(error);

  return (
    <View style={[s.field, style]}>
      {label ? <Text style={s.label}>{label}</Text> : null}
      <View>
        <TextInput
          ref={ref}
          {...input}
          multiline={multiline}
          secureTextEntry={secureTextEntry && !shown}
          placeholderTextColor={theme.placeholder}
          accessibilityLabel={accessibilityLabel ?? label}
          onFocus={(event) => {
            setFocused(true);
            onFocus?.(event);
          }}
          onBlur={(event) => {
            setFocused(false);
            onBlur?.(event);
          }}
          style={[
            s.box,
            multiline && !startsShort && s.multiline,
            secureTextEntry && s.secret,
            multiline && maxLines ? { maxHeight: boxHeight(maxLines, fontScale) } : null,
            focused && s.focused,
            error ? s.errorBox : null,
          ]}
        />
        {secureTextEntry ? (
          <HeaderButton
            icon={shown ? "eye-off" : "eye"}
            variant="plain"
            onPress={() => setShown(!shown)}
            accessibilityLabel={t(shown ? "common.hide_password" : "common.show_password")}
            color={theme.textSecondary}
            style={s.eye}
          />
        ) : null}
      </View>
      {note ? (
        <Text
          style={[s.note, error ? s.errorNote : null]}
          accessibilityLiveRegion={error ? "polite" : undefined}
        >
          {note}
        </Text>
      ) : null}
    </View>
  );
}

const BORDER = 1;

/**
 * The box's height for `lines` lines of its text, which grows with the reader's text size
 * (`fontScale`, never below 1): the lines, its padding and its border.
 */
function boxHeight(lines: number, fontScale: number): number {
  return lines * Type.body.lineHeight * Math.max(fontScale, 1) + Space.sm * 2 + BORDER * 2;
}

function makeStyles(t: Theme) {
  return StyleSheet.create({
    field: { gap: Space.xs },
    label: { ...Type.label, color: t.textSecondary },
    box: {
      ...Type.body,
      color: t.text,
      minHeight: Space.xl + Space.gutter,
      paddingHorizontal: Space.md,
      paddingVertical: Space.sm,
      borderRadius: Radius.lg,
      borderWidth: BORDER,
      borderColor: t.border,
      backgroundColor: t.surface,
    },
    multiline: { minHeight: Space.xl * 3, textAlignVertical: "top" },
    secret: { paddingRight: HEADER_BUTTON_SIZE + Space.xs },
    // Centred in the box's least height.
    eye: { position: "absolute", right: Space.xxs, top: 0, bottom: 0, height: "100%" },
    focused: { borderColor: t.primary },
    errorBox: { borderColor: t.danger },
    note: { ...Type.caption, color: t.textSecondary },
    errorNote: { color: t.danger },
  });
}
