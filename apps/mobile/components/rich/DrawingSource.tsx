/**
 * What a drawn card (a molecule, a diagram) shows in its drawing's place: why it could not
 * be drawn, or the drawing's source text with a line saying this build draws none. Each card
 * keeps its own padding (`style`).
 */
import { useMemo } from "react";
import { StyleSheet, Text, View, type StyleProp, type ViewStyle } from "react-native";

import { CODE_FACE } from "@/lib/theme/fonts";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";

type Boxed = { style?: StyleProp<ViewStyle> };

export function DrawingFailed({ message, style }: Boxed & { message: string }) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  return (
    <View style={[s.box, style]}>
      <Icon name="alert-circle" size={IconSize.sm} color={theme.danger} />
      <Text style={[s.source, { color: theme.danger }]}>{message}</Text>
    </View>
  );
}

export function DrawingSource({
  source,
  hint,
  numberOfLines,
  style,
}: Boxed & { source: string; hint?: string; numberOfLines?: number }) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  return (
    <View style={[s.box, style]}>
      <Text style={s.source} numberOfLines={numberOfLines}>
        {source}
      </Text>
      {hint ? <Text style={s.hint}>{hint}</Text> : null}
    </View>
  );
}

function makeStyles(t: Theme) {
  return StyleSheet.create({
    box: {
      backgroundColor: t.contentSurface,
      borderBottomWidth: StyleSheet.hairlineWidth,
      borderBottomColor: t.border,
    },
    source: { ...Type.meta, ...CODE_FACE, lineHeight: 18, color: t.textSecondary },
    hint: { ...Type.meta, color: t.textTertiary, marginTop: Space.xs },
  });
}
