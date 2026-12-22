import { useEffect, useMemo } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";

import { useRichBlockPlace } from "@/components/rich/useRichBlockPlace";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";

type PageButtonProps = {
  label: string;
  loadingLabel: string;
  loading: boolean;
  onPress: () => void;
};

/**
 * Load earlier (or newer) messages. While the page loads it says so, with a spinner, and a
 * screen reader hears it busy: it showed "…" and kept its old name.
 */
export function PageButton({ label, loadingLabel, loading, onPress }: PageButtonProps) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const shown = loading ? loadingLabel : label;
  return (
    <Pressable
      style={s.button}
      hitSlop={{ top: 5, bottom: 5 }}
      onPress={onPress}
      disabled={loading}
      accessibilityRole="button"
      accessibilityLabel={shown}
      accessibilityState={{ busy: loading, disabled: loading }}
    >
      {loading ? <ActivityIndicator size="small" color={theme.primary} /> : null}
      <Text style={s.label}>{shown}</Text>
    </Pressable>
  );
}

/**
 * "Load earlier", telling the thread whether it is on screen, measured as rich blocks are
 * (`useRichBlockPlace`): a page held for unsaved rows is read by itself only then.
 */
export function OlderPageButton({ onSeen, ...button }: PageButtonProps & { onSeen?: (seen: boolean) => void }) {
  const { ref: placeRef, onScreen } = useRichBlockPlace();
  useEffect(() => {
    if (!onSeen) return;
    onSeen(onScreen);
    return () => onSeen(false);
  }, [onSeen, onScreen]);
  return (
    <View ref={placeRef} collapsable={false} testID="load-earlier-row">
      <PageButton {...button} />
    </View>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    button: {
      alignSelf: "center",
      flexDirection: "row",
      alignItems: "center",
      gap: Space.xs,
      marginVertical: Space.sm,
      paddingHorizontal: Space.md,
      paddingVertical: Space.xs,
      borderRadius: Radius.full,
      backgroundColor: theme.surface,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: theme.border,
    },
    label: { ...Type.label, color: theme.primary },
  });
}
