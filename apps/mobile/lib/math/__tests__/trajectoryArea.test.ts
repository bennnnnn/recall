import { parseGraphSpec } from "@/lib/math/graphSpec";
import { areaToAxis } from "@/lib/math/trajectory";

const isobar = { type: "trajectory", expr: "P(V)", points: [[5, 150], [2, 150]] };

it("only enables area shading for an explicit boolean in a sampled graph", () => {
  const read = (value: unknown) =>
    parseGraphSpec(JSON.stringify({ ...isobar, shade_to_zero: value }));
  expect(read(true)?.shade_to_zero).toBe(true);
  for (const value of [false, "true", 1, undefined]) {
    expect(read(value)?.shade_to_zero).toBe(false);
  }
  expect(read(true)?.points).toEqual(isobar.points);
});

it("fills only between the supplied volumes without changing playback order", () => {
  for (const [start, end] of [[100, 260], [260, 100]]) {
    const line = [{ px: start, py: 40 }, { px: end, py: 40 }];
    expect(areaToAxis(line, 200)).toEqual([
      { px: start, py: 200 }, ...line, { px: end, py: 200 },
    ]);
    expect(line).toHaveLength(2);
  }
  expect(areaToAxis([], 20)).toEqual([]);
});
