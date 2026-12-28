import { useMemo } from "react";
import { Pressable, StyleSheet, View } from "react-native";

import { KeyLabel } from "@/features/chat/components/MathKey";
import { symbolA11yLabel, type MathKeyboardSymbol } from "@/lib/math/keyboard/catalog";
import { CHOICE_HEIGHT, CHOICES_PADDING, type ChoicesFrame } from "@/lib/math/keyboard/choices";
import { Radius } from "@/lib/theme/radius";
import { shadowOverlay } from "@/lib/theme/shadow";
import { Theme, useTheme } from "@/lib/theme/colors";

type Props = {
  frame: ChoicesFrame;
  choices: readonly MathKeyboardSymbol[];
  /** The one under the finger that still holds the key. */
  picked: number | null;
  onChoose: (spec: MathKeyboardSymbol) => void;
  onClose: () => void;
};

/** A held key's choices, over the key; a tap anywhere else on the pad puts them away. */
export function MathKeyChoices({ frame, choices, picked, onChoose, onClose }: Props) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  // Each line is its own row: left to wrap, a card exactly two choices wide put the second
  // under the first on a 428 pt phone, whose widths round a hair past the card's.
  const lines = choices.map((_, at) => at).filter((at) => at % frame.perLine === 0);
  return (
    <>
      <Pressable
        style={StyleSheet.absoluteFill}
        onPress={onClose}
        accessible={false}
        importantForAccessibility="no"
        testID="math-key-choices-away"
      />
      <View
        style={[s.card, { left: frame.left, top: frame.top, width: frame.width, height: frame.height }]}
        testID="math-key-choices"
      >
        {lines.map((line) => (
          <View key={line} style={s.line}>
            {choices.slice(line, line + frame.perLine).map((spec, place) => (
              <Pressable
                key={spec.id}
                onPress={() => onChoose(spec)}
                style={({ pressed }) => [
                  s.choice, { width: frame.choiceWidth }, (line + place === picked || pressed) && s.picked,
                ]}
                accessibilityRole="button"
                accessibilityLabel={symbolA11yLabel(spec)}
                testID={`math-choice-${spec.id}`}
              >
                {({ pressed }) => (
                  <KeyLabel
                    label={spec.label}
                    color={line + place === picked || pressed ? theme.onPrimary : theme.text}
                  />
                )}
              </Pressable>
            ))}
          </View>
        ))}
      </View>
    </>
  );
}

const makeStyles = (theme: Theme) =>
  StyleSheet.create({
    card: {
      position: "absolute",
      padding: CHOICES_PADDING,
      borderRadius: Radius.sm,
      backgroundColor: theme.isDark ? theme.control : theme.surface,
      ...shadowOverlay(theme),
    },
    line: { flexDirection: "row" },
    choice: { height: CHOICE_HEIGHT, borderRadius: Radius.xs, alignItems: "center", justifyContent: "center" },
    picked: { backgroundColor: theme.primary },
  });
