/**
 * The one line every card and figure shows when its drawing could not be made: an icon and
 * a quiet sentence. Not red: the reply around it is fine, and there is nothing to retry.
 */
import { StyleSheet, Text, View } from "react-native";

import { Space } from "@/lib/theme/space";
import { useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";

type Props = {
  message: string;
  /** Inside a card, which has no padding of its own. */
  inset?: boolean;
  testID?: string;
};

export function DrawingFailed({ message, inset = false, testID }: Props) {
  const theme = useTheme();
  return (
    <View style={[styles.note, inset && styles.inset]} testID={testID}>
      <Icon name="alert-circle" size={IconSize.sm} color={theme.textSecondary} />
      <Text style={[styles.text, { color: theme.textSecondary }]}>{message}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  note: { flexDirection: "row", alignItems: "center", gap: Space.xs, marginVertical: Space.xs },
  inset: { padding: Space.md, marginVertical: 0 },
  text: { ...Type.compact, flexShrink: 1 },
});
