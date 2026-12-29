import { useEffect, useMemo } from "react";
import { StyleSheet } from "react-native";
import Animated, { useAnimatedStyle, useSharedValue, withSequence, withTiming } from "react-native-reanimated";

import { Layer } from "@/lib/theme/layer";
import { Motion } from "@/lib/theme/motion";
import { Radius } from "@/lib/theme/radius";
import { type Theme, useTheme, withAlpha } from "@/lib/theme/colors";

export type Point = { x: number; y: number };

const SIZE = 44;
/** The finger's glide from one control to the next. */
export const GLIDE_MS = 420;

/** Where the tour taps: a disc that glides to `at` and dips with each tap (`taps` counts them). */
export function Finger({ at, taps }: { at: Point | null; taps: number }) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const x = useSharedValue(at?.x ?? 0);
  const y = useSharedValue(at?.y ?? 0);
  const shown = useSharedValue(0);
  const press = useSharedValue(1);
  const [toX, toY] = [at?.x, at?.y];
  useEffect(() => {
    if (toX === undefined || toY === undefined) {
      shown.value = withTiming(0, { duration: Motion.duration.standard });
      return;
    }
    // It appears where it first taps, and glides from there on.
    const duration = shown.value === 0 ? 0 : GLIDE_MS;
    x.value = withTiming(toX, { duration, easing: Motion.easing.inOut });
    y.value = withTiming(toY, { duration, easing: Motion.easing.inOut });
    shown.value = withTiming(1, { duration: Motion.duration.standard });
  }, [shown, toX, toY, x, y]);
  useEffect(() => {
    if (taps === 0) return;
    press.value = withSequence(
      withTiming(0.7, { duration: Motion.duration.press }),
      withTiming(1, { duration: Motion.duration.standard }),
    );
  }, [press, taps]);
  const style = useAnimatedStyle(() => ({
    opacity: shown.value,
    transform: [{ translateX: x.value - SIZE / 2 }, { translateY: y.value - SIZE / 2 }, { scale: press.value }],
  }));
  return <Animated.View style={[s.finger, style]} pointerEvents="none" testID="tour-finger" />;
}

const makeStyles = (theme: Theme) =>
  StyleSheet.create({
    finger: {
      position: "absolute",
      left: 0,
      top: 0,
      zIndex: Layer.sheet + 1,
      width: SIZE,
      height: SIZE,
      borderRadius: Radius.full,
      backgroundColor: withAlpha(theme.primary, 0.35),
      borderWidth: 2,
      borderColor: withAlpha(theme.primary, 0.8),
    },
  });
