import {
  layoutSimulationScene,
  parseSimulationSpec,
  simulationTransform,
  type SimulationSpec,
} from "@/lib/physics/simulation";
import { sceneAnchors } from "@/components/rich/simulation/useSimulationScene";

function anchorsOf(raw: object) {
  const spec = parseSimulationSpec(JSON.stringify(raw)) as SimulationSpec;
  const transform = simulationTransform(spec, 300, 220, 12);
  const layout = layoutSimulationScene(spec, transform, 300, 220, (text) => text.length * 6, 11);
  return sceneAnchors(spec, transform, layout);
}

const box = (path: number[][]) => ({ path, radius: 0.3, shape: "box" });

describe("a spring scene's support", () => {
  it("hangs a mass below a ceiling when its whole path is under the anchor", () => {
    const anchors = anchorsOf({
      type: "spring",
      bodies: [box([[0, -4], [0, -3], [0, -2], [0, -3]])],
      x_min: -2.7,
      x_max: 2.7,
      y_min: -5,
      y_max: 0.4,
      ground: false,
      anchor: [0, 0],
    });
    expect(anchors.anchor).not.toBeNull();
    // A level hatched bar across the anchor, as a pendulum's ceiling.
    expect(anchors.ceiling?.bar.y1).toBe(anchors.anchor?.py);
    expect(anchors.ceiling?.bar.y2).toBe(anchors.anchor?.py);
  });

  it("keeps the wall of a spring lying flat on the ground", () => {
    const anchors = anchorsOf({
      type: "spring",
      bodies: [box([[0, 0.16], [1, 0.16], [-1, 0.16]])],
      x_min: -3,
      x_max: 2,
      y_min: 0,
      y_max: 1,
      ground: true,
      anchor: [-2, 0.16],
    });
    expect(anchors.ceiling).toBeNull();
  });
});
