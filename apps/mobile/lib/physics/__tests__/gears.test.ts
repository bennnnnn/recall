import { parseSimulationSpec } from "@/lib/physics/simulation/parse";
import { simulationIsAnimated } from "@/lib/physics/simulation/paths";

function read(gear: unknown) {
  return parseSimulationSpec(JSON.stringify({
    type: "free_body", x_min: -30, x_max: 30, y_min: -20, y_max: 20,
    bodies: [{ path: [[8.4, 0], [0, 8.4]], radius: 1, gear }],
  }));
}

test("a gear decorates a moving reference point without changing its clock", () => {
  const spec = read({ teeth: 12, centre: [0, 0] });
  if (!spec) throw new Error("missing gear");
  expect(simulationIsAnimated(spec)).toBe(true);
  expect(spec.bodies[0].gear).toEqual({ teeth: 12, centre: { x: 0, y: 0 } });
  expect(read(undefined)?.bodies[0].gear).toBeUndefined();
});

test("a malformed hub or unbounded path complexity refuses the scene", () => {
  for (const teeth of [7, 81, 12.5, "12", null]) {
    expect(read({ teeth, centre: [0, 0] })).toBeNull();
  }
  expect(read({ teeth: 24, centre: [0, null] })).toBeNull();
});
