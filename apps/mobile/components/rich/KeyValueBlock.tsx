import { useMemo } from "react";
import { StyleSheet, Text, View } from "react-native";

import { cardFrame } from "@/components/rich/cardFrame";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { Space } from "@/lib/theme/space";

type Props = { rows: { key: string; value: string }[] };

export function KeyValueBlock({ rows }: Props) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);

  return (
    <View style={s.wrap}>
      {rows.map((row, i) => (
        <View key={`${row.key}-${i}`} style={[s.row, i > 0 && s.rowBorder]}>
          <Text style={s.key}>{row.key}</Text>
          <Text style={s.value} selectable>
            {row.value || "—"}
          </Text>
        </View>
      ))}
    </View>
  );
}

function makeStyles(t: Theme) {
  return StyleSheet.create({
    wrap: {
      ...cardFrame(t),
      alignSelf: "stretch",
      overflow: "hidden",
    },
    row: {
      flexDirection: "row",
      gap: Space.sm,
      paddingHorizontal: Space.sm,
      paddingVertical: Space.sm,
      // Key (14pt) and value (15pt) share a first baseline.
      alignItems: "baseline",
    },
    rowBorder: {
      borderTopWidth: StyleSheet.hairlineWidth,
      borderTopColor: t.border,
    },
    key: {
      width: "38%",
      ...Type.label,
      color: t.textSecondary,
    },
    value: { flex: 1, ...Type.callout, ...Weight.regular, color: t.text },
  });
}
