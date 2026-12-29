import { useContext, useEffect, useMemo, useRef, useState } from "react";
import { Animated, Easing, StyleSheet, type ViewInstance } from "react-native";

import { calculatorTones } from "@/features/chat/components/calculatorTones";
import { CaretPlaced, MathDraftSize } from "@/features/chat/components/mathDraftSize";
import { DRAFT_TEXT_SIZE } from "@/lib/math/keyboard/draftText";
import { Theme, useTheme } from "@/lib/theme/colors";

const CARET_BLINK_MS = 450;
/** The caret of a draft at the message size; it grows and shrinks with the text beside it. */
const CARET_HEIGHT = 18;
const CARET_MIN_HEIGHT = 14;

type Props = {
  testID?: string;
  /** Between two characters: it takes no room, so stepping through a number moves no digit. */
  between?: boolean;
};

/** Blinking insert caret while the math pad owns the keyboard. */
export function MathComposerCaret({ testID, between = false }: Props) {
  const theme = useTheme();
  const { size } = useContext(MathDraftSize);
  const s = useMemo(() => makeStyles(theme, size), [theme, size]);
  const placed = useContext(CaretPlaced);
  const ref = useRef<ViewInstance>(null);
  const [opacity] = useState(() => new Animated.Value(1));

  useEffect(() => {
    if (process.env.NODE_ENV === "test") return;
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(opacity, {
          toValue: 0.15,
          duration: CARET_BLINK_MS,
          easing: Easing.inOut(Easing.ease),
          useNativeDriver: true,
        }),
        Animated.timing(opacity, {
          toValue: 1,
          duration: CARET_BLINK_MS,
          easing: Easing.inOut(Easing.ease),
          useNativeDriver: true,
        }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [opacity]);

  return (
    <Animated.View
      ref={ref}
      testID={testID}
      onLayout={() => { if (ref.current) placed?.(ref.current); }}
      style={[s.caret, between && s.between, { opacity }]}
    />
  );
}

function makeStyles(theme: Theme, size: number) {
  return StyleSheet.create({
    caret: {
      width: 2,
      height: Math.max(CARET_MIN_HEIGHT, Math.round((CARET_HEIGHT * size) / DRAFT_TEXT_SIZE)),
      borderRadius: 1,
      backgroundColor: calculatorTones(theme).primary,
    },
    between: { marginHorizontal: -1 },
  });
}
