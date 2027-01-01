import { useMemo, useState } from "react";
import { Platform, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { calculatorTones } from "@/features/chat/components/calculatorTones";
import { MathConverterUnitSheet } from "@/features/chat/components/MathConverterUnitSheet";
import { KEY_FONT_SCALE_MAX } from "@/features/chat/components/MathKey";
import type { UnitConverter } from "@/features/chat/hooks/useUnitConverter";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";

/**
 * The conversion in the open space over the keys, each number beside its unit. The result wears
 * the green every answer on the math keyboard's page does.
 */
export function ConverterPage({ converter }: { converter: UnitConverter }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const [pickerFor, setPickerFor] = useState<"from" | "to" | null>(null);
  const { from, to, digits, result, category } = converter;
  return (
    <>
      <ScrollView
        style={s.page}
        contentContainerStyle={s.content}
        bounces={false}
        keyboardShouldPersistTaps="handled"
        testID="math-converter-page"
      >
        <Side s={s} side="from" value={digits} unit={from} onPick={() => setPickerFor("from")} />
        <View style={s.divider}>
          <View style={s.line} />
          <Pressable
            onPress={converter.swap}
            style={({ pressed }) => [s.swap, pressed && s.pressed]}
            android_ripple={{ color: theme.pressed, borderless: true }}
            accessibilityRole="button"
            accessibilityLabel={t("chat.math_converter_swap")}
            testID="math-converter-swap"
          >
            <View style={s.upright}><Icon name="swap" size={IconSize.sm} color={theme.primary} /></View>
          </Pressable>
          <View style={s.line} />
        </View>
        <Side s={s} side="to" value={result} unit={to} onPick={() => setPickerFor("to")} />
      </ScrollView>
      <MathConverterUnitSheet
        visible={pickerFor != null}
        category={category}
        selectedId={(pickerFor === "to" ? to : from)?.id ?? ""}
        onClose={() => setPickerFor(null)}
        onPickCategory={converter.pickCategory}
        onPickUnit={(id) => {
          if (pickerFor) converter.pickUnit(pickerFor, id);
          setPickerFor(null);
        }}
      />
    </>
  );
}

function Side({ s, side, value, unit, onPick }: {
  s: ReturnType<typeof makeStyles>;
  side: "from" | "to";
  value: string;
  unit: UnitConverter["from"];
  onPick: () => void;
}) {
  const theme = useTheme();
  return (
    <View style={s.side}>
      <Text
        style={[s.value, side === "to" && s.result]}
        numberOfLines={1}
        adjustsFontSizeToFit
        minimumFontScale={0.4}
        maxFontSizeMultiplier={KEY_FONT_SCALE_MAX}
        accessibilityLiveRegion={side === "to" ? "polite" : "none"}
        testID={`math-converter-${side}-value`}
      >
        {value}
      </Text>
      <Pressable
        onPress={onPick}
        android_ripple={{ color: theme.pressed, foreground: true }}
        style={({ pressed }) => [s.unit, Platform.OS === "ios" && pressed && s.pressed]}
        accessibilityRole="button"
        accessibilityLabel={unit?.prompt ?? ""}
        testID={`math-converter-${side}-unit`}
      >
        <Text style={s.unitLabel} numberOfLines={1} maxFontSizeMultiplier={KEY_FONT_SCALE_MAX}>
          {unit?.symbol ?? ""}
        </Text>
        <Icon name="chevron-down" size={IconSize.xxs} color={theme.primary} />
      </Pressable>
    </View>
  );
}

const VALUE_SIZE = 44;

const makeStyles = (theme: Theme) =>
  StyleSheet.create({
    page: { flex: 1, alignSelf: "stretch" },
    content: { flexGrow: 1, justifyContent: "center", paddingHorizontal: Space.xxs, gap: Space.xxs },
    side: { flexDirection: "row", alignItems: "center", gap: Space.sm },
    value: { flex: 1, ...Type.title, fontSize: VALUE_SIZE, lineHeight: VALUE_SIZE * 1.25, color: theme.text },
    result: { color: calculatorTones(theme).primary },
    unit: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "flex-end",
      gap: Space.xxs,
      minHeight: Space.minTouch,
      minWidth: Space.minTouch,
      paddingHorizontal: Space.sm,
      borderRadius: Radius.full,
      overflow: "hidden",
      backgroundColor: theme.surfaceAlt,
    },
    unitLabel: { ...Type.callout, color: theme.text },
    divider: { flexDirection: "row", alignItems: "center", gap: Space.xs },
    line: { flex: 1, height: StyleSheet.hairlineWidth, backgroundColor: theme.border },
    swap: { minWidth: Space.minTouch, minHeight: Space.minTouch, alignItems: "center", justifyContent: "center" },
    // The two numbers stand one over the other, so the arrows point up and down.
    upright: { transform: [{ rotate: "90deg" }] },
    pressed: { opacity: 0.55 },
  });
