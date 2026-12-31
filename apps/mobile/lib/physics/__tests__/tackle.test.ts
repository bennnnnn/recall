import { labelObstacles } from "@/lib/physics/simulation/layoutLabels";
import { sceneFrames } from "@/lib/physics/simulation/layoutFrames";
import { parseSimulationSpec } from "@/lib/physics/simulation/parse";
import { simulationTransform } from "@/lib/physics/simulation/viewport";

const scene = {
  type: "free_body", x_min: -2, x_max: 6, y_min: -7.5, y_max: 4.6,
  vectors: [{ anchor: [4,-1], dx: 0, dy: -100, role: "result", label: "Effort 100 N" }],
};
const wheels = [
  { centre: [1,-2], radius: 1, mount: [1,-4] },
  { centre: [3,2], radius: 1, mount: [3,4] },
];
const rope = [[0,4],[0,-2],[1,-3],[2,-2],[2,2],[3,3],[4,2],[4,-1]];

test("the two rims and the blocks take space in every label frame", () => {
  const spec = parseSimulationSpec(JSON.stringify({
    ...scene, tackle: { wheels, rope }, solids: [{ rect: [0,4,4,4.3] }],
  }));
  if (!spec) throw new Error("missing scene");
  expect(spec.tackle?.rope.map(({ x,y }) => [x,y])).toEqual(rope);
  const transform = simulationTransform(spec,300,240,24);
  const frames = sceneFrames({
    spec, transform, width: 300, height: 240, measureText: (s) => 6*s.length, fontSize: 12,
  });
  const { fixed } = labelObstacles(frames,null);
  expect(fixed.length).toBeGreaterThan(0);
  for (const frame of fixed) {
    expect(frame).toHaveLength(3);
    expect(frame[0].width).toBeCloseTo(2*transform.scale);
  }
});

test("malformed or ambiguous rope diagrams are refused", () => {
  for (const tackle of [
    { wheels: wheels.slice(1), rope },
    { wheels: [...wheels, null], rope },
    { wheels: [...wheels, { ...wheels[0], mount: [] }], rope },
    { wheels, rope: [[0,0]] },
    { wheels, rope: [...rope,[1,null]] },
    { wheels, rope: Array(161).fill([0,0]) },
  ]) {
    expect(parseSimulationSpec(JSON.stringify({ ...scene,tackle }))).toBeNull();
  }
  expect(parseSimulationSpec(JSON.stringify({
    ...scene,tackle: { wheels, rope },pulley: wheels[0],
  }))).toBeNull();
  expect(parseSimulationSpec(JSON.stringify(scene))?.tackle).toBeUndefined();
});
