/**
 * What a chart card shows when its chart cannot be drawn: one line saying so and the
 * chart's data as a small table when it has any. Never a blank plot, a Vega error
 * message or the chart's source.
 */
import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { ScrollView, StyleSheet, Text, View } from "react-native";

import { DrawingFailed } from "@/components/rich/DrawingFailed";
import type { ChartTable } from "@/lib/chart/spec";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";

type Props = { table: ChartTable | null };

export function ChartFallback({ table }: Props) {
  const theme = useTheme();
  const { t } = useTranslation();
  const s = useMemo(() => makeStyles(theme), [theme]);

  return (
    <View style={s.wrap}>
      <DrawingFailed message={t(table ? "rich.chart_data_instead" : "rich.chart_error")} />
      {table ? (
        <ScrollView keyboardShouldPersistTaps="handled" horizontal showsHorizontalScrollIndicator={false}>
          <View style={s.table}>
            {[table.columns, ...table.rows].map((row, r) => (
              <View key={r} style={[s.row, r > 0 && s.rowBorder]}>
                {row.map((value, c) => (
                  <Text key={c} style={[s.cell, r === 0 && s.headerCell]} numberOfLines={1}>
                    {value}
                  </Text>
                ))}
              </View>
            ))}
          </View>
        </ScrollView>
      ) : null}
    </View>
  );
}

function makeStyles(t: Theme) {
  return StyleSheet.create({
    wrap: { padding: Space.md, gap: Space.sm },
    table: {
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: t.border,
      borderRadius: Radius.xs,
    },
    row: { flexDirection: "row" },
    rowBorder: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: t.border },
    cell: {
      ...Type.meta,
      fontVariant: ["tabular-nums"],
      color: t.text,
      minWidth: 72,
      maxWidth: 160,
      paddingHorizontal: Space.sm,
      paddingVertical: Space.xxs,
    },
    headerCell: { ...Weight.semibold, color: t.textSecondary },
  });
}
