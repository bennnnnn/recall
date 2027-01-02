import { useContext, useEffect, useMemo, useRef, useState } from "react";
import { Animated, Easing, StyleSheet, type ViewInstance } from "react-native";

import { CaretPlaced, MathDraftSize } from "@/features/chat/components/mathDraftSize";
import { DRAFT_TEXT_SIZE } from "@/lib/math/keyboard/draftText";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Motion, useReduceMotion } from "@/lib/theme/motion";

// Even the dimmest frame needs to show the insertion point against the page.
const CARET_MIN_OPACITY = 0.35;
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
  const reduceMotion = useReduceMotion();
  const ref = useRef<ViewInstance>(null);
  const [phase] = useState(() => new Animated.Value(0));
  // Hold full brightness for half the beat, then dip briefly without disappearing.
  const opacity = useMemo(() => phase.interpolate({
    inputRange: [0, 0.5, 0.62, 0.88, 1],
    outputRange: [1, 1, CARET_MIN_OPACITY, CARET_MIN_OPACITY, 1],
  }), [phase]);

  useEffect(() => {
    phase.setValue(0);
    if (reduceMotion || process.env.NODE_ENV === "test") return;
    const loop = Animated.loop(
      Animated.timing(phase, {
        toValue: 1,
        duration: Motion.duration.pulse * 2,
        easing: Easing.linear,
        useNativeDriver: true,
        isInteraction: false,
      }),
    );
    loop.start();
    return () => loop.stop();
  }, [phase, reduceMotion]);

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
      backgroundColor: theme.primary,
    },
    between: { marginHorizontal: -1 },
  });
}
