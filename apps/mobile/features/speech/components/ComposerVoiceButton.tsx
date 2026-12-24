import type { ReactNode } from "react";
import { Pressable, StyleSheet, View, type AccessibilityState } from "react-native";

type Props = {
  /** The composer's control size: the button sits in its row. */
  size: number;
  disabled?: boolean;
  /** Looks off but still takes the tap (offline: the tap says why). */
  dimmed?: boolean;
  onPress: () => void;
  accessibilityLabel: string;
  accessibilityHint?: string;
  accessibilityState?: AccessibilityState;
  testID?: string;
  /** The inner square the glyph sits on. */
  surfaceTestID: string;
  children: ReactNode;
};

/** A voice control in the composer's row (the mic): a square of the row's size. */
export function ComposerVoiceButton({
  size,
  disabled,
  dimmed,
  onPress,
  accessibilityLabel,
  accessibilityHint,
  accessibilityState,
  testID,
  surfaceTestID,
  children,
}: Props) {
  const box = { width: size, height: size };
  return (
    <Pressable
      style={[styles.hit, box, (disabled || dimmed) && styles.dim]}
      onPress={onPress}
      disabled={disabled}
      hitSlop={8}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityHint={accessibilityHint}
      accessibilityState={accessibilityState}
      testID={testID}
    >
      <View testID={surfaceTestID} style={[styles.btn, box]}>
        {children}
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  hit: {
    alignItems: "center",
    justifyContent: "center",
  },
  dim: { opacity: 0.55 },
  btn: {
    alignItems: "center",
    justifyContent: "center",
  },
});
