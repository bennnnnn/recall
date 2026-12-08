/**
 * Confetti falling once over the screen: the welcome to Pro's celebration. Each piece is a
 * small strip in one of the app's accent colours, falling from above the screen with a drift
 * and a spin. Laid out from the piece's index, never Math.random, so it renders the same in
 * tests. Draws nothing to a screen reader.
 */
import { useEffect, useMemo } from "react";
import { StyleSheet, useWindowDimensions, View } from "react-native";
import Animated, { Easing, useAnimatedStyle, useSharedValue, withDelay, withTiming } from "react-native-reanimated";

import { ACCENTS } from "@/lib/theme/accent";
import { useTheme } from "@/lib/theme/colors";

const PIECES = 48;
/** The slowest piece's fall; the welcome closes about when it lands. */
export const CONFETTI_MS = 2600;

type Piece = { left: number; delay: number; duration: number; drift: number; spin: number; width: number; color: string };

/** A number in [0, 1) from a seed: the same layout every time. */
function unit(seed: number): number {
  const x = Math.sin(seed * 12.9898) * 43758.5453;
  return x - Math.floor(x);
}

function layout(width: number, colors: readonly string[]): Piece[] {
  return Array.from({ length: PIECES }, (_, i) => ({
    left: unit(i + 1) * width,
    delay: unit(i + 101) * 500,
    duration: CONFETTI_MS - 500 - unit(i + 201) * 700,
    drift: (unit(i + 301) - 0.5) * 120,
    spin: (unit(i + 401) - 0.5) * 1440,
    width: 6 + unit(i + 501) * 4,
    color: colors[i % colors.length],
  }));
}

function ConfettiPiece({ piece, fall }: { piece: Piece; fall: number }) {
  const progress = useSharedValue(0);
  useEffect(() => {
    progress.value = withDelay(piece.delay, withTiming(1, { duration: piece.duration, easing: Easing.in(Easing.quad) }));
  }, [piece, progress]);
  const style = useAnimatedStyle(() => ({
    transform: [
      { translateY: progress.value * fall },
      { translateX: piece.drift * progress.value },
      { rotate: `${piece.spin * progress.value}deg` },
    ],
  }));
  return (
    <Animated.View
      style={[styles.piece, { left: piece.left, width: piece.width, height: piece.width * 1.6, backgroundColor: piece.color }, style]}
    />
  );
}

export function Confetti() {
  const theme = useTheme();
  const { width, height } = useWindowDimensions();
  const pieces = useMemo(() => {
    const scheme = theme.isDark ? "dark" : "light";
    const colors = Object.values(ACCENTS).map((accent) => accent[scheme].primary);
    return layout(width, [theme.success, theme.warning, ...colors]);
  }, [theme, width]);
  return (
    <View style={StyleSheet.absoluteFill} pointerEvents="none" accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {pieces.map((piece, index) => (
        <ConfettiPiece key={index} piece={piece} fall={height + 40} />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({ piece: { position: "absolute", top: -20, borderRadius: 2 } });
