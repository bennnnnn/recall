/**
 * The live talk orb, drawn by one Skia shader (`fluidOrb.ts`). Two values change per frame, both
 * on the UI thread: where the colours have drifted to, and how loud the voice is. Loaded lazily,
 * and only once `fluidOrbEffect()` has a shader.
 */
import { useEffect, useMemo } from "react";
import { PixelRatio } from "react-native";
import { Canvas, Fill, Shader } from "@shopify/react-native-skia";
import {
  cancelAnimation,
  Easing,
  useDerivedValue,
  useSharedValue,
  withRepeat,
  withTiming,
  type SharedValue,
} from "react-native-reanimated";

import { fluidOrbEffect, ORB_TURN_S } from "@/features/speech/components/fluidOrb";
import type { OrbColors } from "@/features/speech/model/orbColors";

type Props = {
  size: number;
  colors: OrbColors;
  /** How loud Raylem's voice is, 0 to 1. */
  level: SharedValue<number>;
  /** The colours drift; still with reduce motion on, or while the phone saves power. */
  drifting: boolean;
};

export default function FluidOrbCanvas({ size, colors, level, drifting }: Props) {
  const effect = fluidOrbEffect();
  const turn = useSharedValue(0);

  useEffect(() => {
    if (!drifting) return;
    turn.value = 0;
    turn.value = withRepeat(withTiming(1, { duration: ORB_TURN_S * 1000, easing: Easing.linear }), -1, false);
    return () => cancelAnimation(turn);
  }, [drifting, turn]);

  const still = useMemo(
    () => ({
      uSize: [size, size],
      uDeep: colors.deep,
      uMain: colors.main,
      uWarm: colors.warm,
      uCool: colors.cool,
      // About one device pixel and a half of edge softening, of the radius.
      uAa: 3 / (size * PixelRatio.get()),
    }),
    [colors, size],
  );
  const uniforms = useDerivedValue(() => ({ ...still, uTurn: turn.value, uLevel: level.value }));

  if (!effect) return null;
  return (
    <Canvas style={{ width: size, height: size }} testID="live-talk-orb-fluid">
      <Fill>
        <Shader source={effect} uniforms={uniforms} />
      </Fill>
    </Canvas>
  );
}
