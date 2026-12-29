import { memo } from "react";
import { StyleSheet, View } from "react-native";
import { useTranslation } from "react-i18next";

import { MathKey } from "@/features/chat/components/MathKey";
import type { UnitConverter } from "@/features/chat/hooks/useUnitConverter";
import { PAD_GAP } from "@/lib/math/keyboard/pad";

type Props = {
  keyHeight: number;
  converter: UnitConverter;
  onAsk: (text: string) => void;
  onStop: () => void;
  streaming: boolean;
  /** A send would go nowhere now: the day's limit, or one still under way. Stop is never held. */
  askHeld: boolean;
};

/** The Converter tab's keys; the conversion itself is over them (`ConverterPage`). */
export const MathConverterPad = memo(function MathConverterPad({ keyHeight, converter, onAsk, onStop, streaming, askHeld }: Props) {
  const { t } = useTranslation();
  // Send and Stop play their own haptic (the composer's send, the turn's stopped cue).
  const ask = () => {
    if (streaming) onStop();
    else if (converter.question) onAsk(converter.question);
  };
  const names: Record<string, string> = { back: t("chat.math_keyboard_backspace"), AC: t("chat.math_converter_clear") };
  return (
    <View style={styles.wrap} testID="math-converter">
      {CONVERTER_PAD.map((row, r) => (
        <View key={r} style={styles.row} testID={r === 0 ? "math-converter-numpad" : undefined}>
          {row.map((cell) =>
            cell === "ask" ? (
              <MathKey
                key={cell}
                icon={streaming ? "stop" : "arrow-up"}
                accessibilityLabel={streaming ? t("chat.stop") : t("chat.math_converter_send_a11y")} accent
                testID="math-converter-ask"
                onPress={ask} disabled={askHeld && !streaming}
                height={keyHeight}
                span={2}
              />
            ) : (
              <MathKey
                key={cell}
                label={cell === "back" ? undefined : (names[cell] ?? cell)}
                icon={cell === "back" ? "backspace" : undefined}
                accessibilityLabel={names[cell] ?? cell}
                testID={`math-converter-${cell === "." ? "dot" : cell}`}
                onPress={() => converter.typeKey(cell)}
                height={keyHeight}
                tinted={cell === "back" || cell === "AC"}
              />
            ),
          )}
        </View>
      ))}
    </View>
  );
});

const CONVERTER_PAD = [
  ["7", "8", "9", "back"],
  ["4", "5", "6", "AC"],
  ["1", "2", "3", "±"],
  ["0", ".", "ask"],
] as const;

const styles = StyleSheet.create({
  wrap: { gap: PAD_GAP },
  row: { flexDirection: "row", alignItems: "center", gap: PAD_GAP },
});
