/**
 * The live talk orb, drawn by one Skia shader (`fluidOrb.ts`). Two values change per frame, both
 * on the UI thread: where the clouds have moved to, and how loud the voice is. Loaded lazily,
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

import { fluidOrbEffect, ORB_RUN_S } from "@/features/speech/components/fluidOrb";
import type { OrbColors } from "@/features/speech/model/orbColors";

type Props = {
  size: number;
  colors: OrbColors;
  /** How loud Raylem's voice is, 0 to 1. */
  level: SharedValue<number>;
  /** The clouds move; still with reduce motion on, or while the phone saves power. */
  drifting: boolean;
};

export default function FluidOrbCanvas({ size, colors, level, drifting }: Props) {
  const effect = fluidOrbEffect();
  const time = useSharedValue(0);

  useEffect(() => {
    if (!drifting) return;
    time.value = 0;
    time.value = withRepeat(withTiming(ORB_RUN_S, { duration: ORB_RUN_S * 1000, easing: Easing.linear }), -1, false);
    return () => cancelAnimation(time);
  }, [drifting, time]);

  const still = useMemo(
    () => ({
      uSize: [size, size],
      uDeep: colors.deep,
      uMain: colors.main,
      uLight: colors.light,
      uPale: colors.pale,
      // About one device pixel and a half of edge softening, of the radius.
      uAa: 3 / (size * PixelRatio.get()),
    }),
    [colors, size],
  );
  const uniforms = useDerivedValue(() => ({ ...still, uTime: time.value, uLevel: level.value }));

  if (!effect) return null;
  return (
    <Canvas style={{ width: size, height: size }} testID="live-talk-orb-fluid">
      <Fill>
        <Shader source={effect} uniforms={uniforms} />
      </Fill>
    </Canvas>
  );
}
