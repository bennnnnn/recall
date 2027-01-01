import {
  layoutSimulationScene,
  parseSimulationSpec,
  simulationTransform,
  type SimulationSpec,
} from "@/lib/physics/simulation";
import { sceneLoops } from "@/components/rich/simulation/useSimulationScene";

function orbitLoops(radians: number): boolean {
  const path = Array.from({ length: 61 }, (_, i) => {
    const angle = (radians * i) / 60;
    return [Math.cos(angle), Math.sin(angle)];
  });
  const raw = {
    type: "orbit",
    bodies: [{ path, radius: 0.06 }],
    centre: [0, 0],
    x_min: -1.4,
    x_max: 1.4,
    y_min: -1.4,
    y_max: 1.4,
  };
  const spec = parseSimulationSpec(JSON.stringify(raw)) as SimulationSpec;
  const transform = simulationTransform(spec, 300, 300, 12);
  return sceneLoops(spec, layoutSimulationScene(spec, transform, 300, 300, (t) => t.length * 6, 11));
}

describe("an orbit on the playback clock", () => {
  it("goes round again after a whole lap", () => {
    expect(orbitLoops(2 * Math.PI)).toBe(true);
  });

  it("holds its end when the rotation stops elsewhere", () => {
    expect(orbitLoops(16)).toBe(false);
  });
});
