/* eslint-disable react-hooks/immutability -- Reanimated shared values are mutated on the UI thread by design */
import { useEffect, useMemo } from "react";
import { StyleSheet } from "react-native";
import Animated, {
  cancelAnimation,
  Easing,
  useAnimatedStyle,
  useSharedValue,
  withRepeat,
  withTiming,
} from "react-native-reanimated";

import { SCANNER_SHUTTER_PX } from "@/features/scanner/model/scannerRegion";
import { useReduceMotion } from "@/lib/theme/motion";
import { Radius } from "@/lib/theme/radius";
import { Theme, useTheme } from "@/lib/theme/colors";

const TURN_MS = 900;
/** The shutter's own rim width: the ring is drawn over that rim. */
const RING_WIDTH = 4;

/**
 * The shutter's outer ring while a shot is taken: an arc turns around the rim and the
 * subject's mark stays in the middle (owner, 2026-12-02). With Reduce Motion the whole rim
 * takes the accent colour instead of turning.
 */
export function ShutterProgressRing() {
  const theme = useTheme();
  const reduceMotion = useReduceMotion();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const turn = useSharedValue(0);

  useEffect(() => {
    if (reduceMotion) return undefined;
    turn.value = 0;
    turn.value = withRepeat(withTiming(1, { duration: TURN_MS, easing: Easing.linear }), -1);
    return () => cancelAnimation(turn);
  }, [reduceMotion, turn]);

  const spin = useAnimatedStyle(() => ({
    transform: [{ rotate: `${turn.value * 360}deg` }],
  }));

  return (
    <Animated.View
      pointerEvents="none"
      style={[s.ring, reduceMotion ? s.still : s.arc, reduceMotion ? null : spin]}
      testID="math-scanner-shutter-progress"
    />
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    ring: {
      // Inside the shutter, (0, 0) is inside its rim; the ring sits on the rim itself.
      position: "absolute",
      top: -RING_WIDTH,
      left: -RING_WIDTH,
      width: SCANNER_SHUTTER_PX,
      height: SCANNER_SHUTTER_PX,
      borderRadius: Radius.full,
      borderWidth: RING_WIDTH,
    },
    // A quarter-and-a-bit of the rim in the accent; the rest lets the white rim show.
    arc: {
      borderColor: "transparent",
      borderTopColor: theme.primary,
      borderRightColor: theme.primary,
    },
    still: {
      borderColor: theme.primary,
    },
  });
}
