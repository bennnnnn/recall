/** A single rope over fixed and moving wheels, in the server's drawing order. */
import { Circle, Group, Path } from "@shopify/react-native-skia";

import { linePath, pointsPath } from "@/components/rich/skia/paths";
import { PulleyWheel } from "@/components/rich/simulation/parts";
import type { SceneLayout } from "@/lib/physics/simulation";
import type { SimulationTackle } from "@/lib/physics/simulation/spec";
import { type SimulationTransform, worldToScreen } from "@/lib/physics/simulation/viewport";
import type { Theme } from "@/lib/theme/colors";

type Props = {
  wheel: SceneLayout["pulley"];
  tackle?: SimulationTackle;
  transform: SimulationTransform;
  theme: Theme;
};

export function Pulleys({ wheel, tackle, transform, theme }: Props) {
  if (!tackle) return wheel ? <PulleyWheel layout={wheel} theme={theme} /> : null;
  const project = ({ x, y }: { x: number; y: number }) => worldToScreen(x, y, transform);
  return (
    <>
      {tackle.wheels.map(({ centre, mount, radius }, index) => {
        const { px, py } = project(centre);
        const end = project(mount);
        const r = radius * transform.scale;
        return (
          <Group key={index}>
            <Path
              path={linePath(px, py, end.px, end.py)}
              color={theme.textSecondary}
              style="stroke"
              strokeWidth={2}
            />
            <Circle cx={px} cy={py} r={r} color={theme.bg} />
            <Circle
              cx={px}
              cy={py}
              r={r}
              color={theme.textSecondary}
              style="stroke"
              strokeWidth={1.5}
            />
            <Circle cx={px} cy={py} r={2.5} color={theme.textSecondary} />
          </Group>
        );
      })}
      <Path
        path={pointsPath(tackle.rope.map(project))}
        color={theme.primary}
        style="stroke"
        strokeWidth={2.5}
        strokeJoin="round"
        strokeCap="round"
      />
    </>
  );
}
