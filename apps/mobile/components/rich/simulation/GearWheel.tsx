/** A rigid outline follows the server's sampled reference point. */
import { useMemo } from "react";
import { Circle, Group, Path, Skia } from "@shopify/react-native-skia";
import { useDerivedValue, type SharedValue } from "react-native-reanimated";

import { linePath } from "@/components/rich/skia/paths";
import { trajectoryPointAt } from "@/lib/math/trajectory";
import type { SimulationGear } from "@/lib/physics/simulation/spec";
import {
  type ScreenPoint,
  type SimulationTransform,
  worldToScreen,
} from "@/lib/physics/simulation/viewport";
import { withAlpha } from "@/lib/theme/colors";

// Radial flanks taper towards the tips. Leave clearance on both sides
// of a tooth, including at the root of its partner.
const PROFILE = [
  [-0.30, -2.3], [-0.22, 0], [-0.13, 1.8],
  [0.13, 1.8], [0.22, 0], [0.30, -2.3],
];

function outline(teeth: number, scale: number, x: number, y: number) {
  const path = Skia.PathBuilder.Make();
  for (let i = 0; i < teeth; i++) {
    PROFILE.forEach(([phase, depth], j) => {
      const angle = (2 * Math.PI * (i + phase)) / teeth;
      const r = (teeth + depth) * scale;
      const px = x + r * Math.cos(angle);
      const py = y + r * Math.sin(angle);
      if (i === 0 && j === 0) path.moveTo(px, py);
      else path.lineTo(px, py);
    });
  }
  path.close();
  return path.detach();
}

type Props = {
  gear: SimulationGear;
  track: ScreenPoint[];
  transform: SimulationTransform;
  color: string;
  progress: SharedValue<number>;
};

export function GearWheel({ gear, track, transform, color, progress }: Props) {
  const { px: x, py: y } = worldToScreen(gear.centre.x, gear.centre.y, transform);
  const r = gear.teeth * transform.scale;
  const path = useMemo(
    () => outline(gear.teeth, transform.scale, x, y),
    [gear.teeth, transform.scale, x, y],
  );
  const rotation = useDerivedValue(() => {
    const point = trajectoryPointAt(track, progress.value);
    return [{ rotate: Math.atan2(point.py - y, point.px - x) }];
  });
  return (
    <Group origin={{ x, y }} transform={rotation}>
      <Path path={path} color={withAlpha(color, 0.12)} />
      <Path path={path} color={color} style="stroke" strokeWidth={1.25} strokeJoin="round" />
      <Circle cx={x} cy={y} r={r * 0.48} color={withAlpha(color, 0.42)} style="stroke" />
      <Path path={linePath(x, y, x + r * 0.7, y)} color={color} style="stroke" strokeWidth={1.6} />
      <Circle cx={x} cy={y} r={Math.max(2.5, r * 0.08)} color={color} />
    </Group>
  );
}
