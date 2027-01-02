import { Pressable, StyleSheet, TextInput, View, type StyleProp, type ViewStyle } from "react-native";

import { Icon } from "../icons/Icon";
import { Radius } from "@/lib/theme/radius";
import { shadowRaised } from "@/lib/theme/shadow";
import { Space } from "@/lib/theme/space";
import { useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { IconSize } from "../icons/sizes";

type Props = {
  value: string;
  onChangeText: (text: string) => void;
  placeholder: string;
  onClear?: () => void;
  clearAccessibilityLabel?: string;
  clearTestID?: string;
  style?: StyleProp<ViewStyle>;
};

/** A shadow separates the field in light mode. Dark mode uses a raised fill and outline. */
export function SearchField({
  value,
  onChangeText,
  placeholder,
  onClear,
  clearAccessibilityLabel,
  clearTestID,
  style,
}: Props) {
  const theme = useTheme();
  const s = makeStyles(theme);

  return (
    <View style={[s.bar, style]}>
      <Icon name="search" size={IconSize.sm} color={theme.text} />
      <TextInput
        style={s.input}
        value={value}
        onChangeText={onChangeText}
        placeholder={placeholder}
        accessibilityLabel={placeholder}
        placeholderTextColor={theme.placeholder}
        autoCapitalize="none"
        autoCorrect={false}
        spellCheck={false}
        returnKeyType="search"
      />
      {onClear && value.length > 0 ? (
        <Pressable
          onPress={onClear}
          accessibilityRole="button"
          accessibilityLabel={clearAccessibilityLabel}
          testID={clearTestID}
          hitSlop={{ top: 12, bottom: 12, left: Space.xs, right: Space.xs }}
        >
          <Icon name="close-circle" size={IconSize.sm} color={theme.textTertiary} />
        </Pressable>
      ) : null}
    </View>
  );
}

function makeStyles(theme: ReturnType<typeof useTheme>) {
  return StyleSheet.create({
    bar: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.xs,
      minHeight: Space.minTouch,
      borderRadius: Radius.full,
      paddingHorizontal: Space.sm,
      paddingVertical: Space.xs,
      ...(theme.isDark
        ? { backgroundColor: theme.control, borderColor: theme.borderStrong, borderWidth: 1 }
        : { backgroundColor: theme.bg, ...shadowRaised(theme) }),
    },
    input: {
      flex: 1,
      ...Type.body,
      color: theme.text,
      paddingVertical: 0,
      minHeight: 22,
    },
  });
}
