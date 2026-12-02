import { formatAngleDeg, polygonInteriorAngleMarks } from "@/lib/math/geometryAngles";
import { computeRectangleLabels, computeSectorLabels } from "@/lib/math/geometryLabels";
import { formatTick } from "@/lib/math/numberLineMarks";
import { ruleNumberText } from "@/lib/math/roundingRule";

// The owner's rounding rule (2026-11-18, 2026-11-25), as the server's rounding_rule.py writes it.
describe("ruleNumberText", () => {
  it.each([
    [45, "45"],
    [3, "3"],
    [-3, "-3"],
    [0, "0"],
    [-0, "0"],
    [36.86989764584402, "36.87"],
    [2.25, "2.25"],
    [2.5, "2.50"],
    [-2.5, "-2.50"],
    [57.29577951308232, "57.30"],
    [19394.567, "19394.57"],
    [1500, "1500"],
    [1234567.891, "1234567.89"],
    [0.577, "0.58"],
    [0.125, "0.13"],
    [-0.125, "-0.13"],
    [1.005, "1.01"],
    [2.675, "2.68"],
    [0.05, "0.05"],
    [0.0649, "0.0649"],
    [-0.0649, "-0.0649"],
    [0.00123, "0.00123"],
    [0.09996, "0.100"],
    [0.1 + 0.2, "0.30"],
    [89.99999999999999, "90"],
    [3.0000000000004, "3"],
    [9.995, "10.00"],
    [-9.995, "-10.00"],
  ])("writes %p as %p", (value, text) => {
    expect(ruleNumberText(value)).toBe(text);
  });

  it("writes nothing for a value that is no number", () => {
    expect(ruleNumberText(Number.NaN)).toBe("");
    expect(ruleNumberText(Number.POSITIVE_INFINITY)).toBe("");
  });
});

describe("a figure's angle", () => {
  it.each([
    [90, "90°"],
    [45, "45°"],
    [36.869897, "36.87°"],
    [60.5, "60.50°"],
    [-30, "-30°"],
  ])("formatAngleDeg(%p) is %p", (deg, text) => {
    expect(formatAngleDeg(deg)).toBe(text);
  });

  it("rounds a worked angle by the rule and keeps a given one as written", () => {
    const rectangle = computeRectangleLabels({ type: "rectangle", width: 4, height: 3, angle_deg: 36.87 });
    const square = computeRectangleLabels({ type: "rectangle", width: 3, height: 3, angle_deg: 45 });
    const sector = computeSectorLabels({ type: "sector", radius: 2, angle_deg: 57.29577951308232 });
    const quarter = computeSectorLabels({ type: "sector", radius: 2, angle_deg: 90 });
    const given = computeSectorLabels({ type: "sector", radius: 2.5, angle_deg: 72.5 });
    expect([rectangle.angle, square.angle, sector.angle, quarter.angle, given.angle]).toEqual([
      "36.87°",
      "45°",
      "57.2958°",
      "90°",
      "72.5°",
    ]);
  });

  it("keeps the server's own label", () => {
    const rectangle = computeRectangleLabels({
      type: "rectangle",
      width: 4,
      height: 3,
      angle_deg: 36.87,
      labels: { angle: "36.9°" },
    });
    expect(rectangle.angle).toBe("36.9°");
  });
});

describe("a number line's tick", () => {
  it.each([
    [3, "3"],
    [-4, "-4"],
    [-0, "0"],
    [2.25, "2.25"],
    [2.5, "2.50"],
    [-1.5, "-1.50"],
    [0.1 + 0.2, "0.30"],
  ])("formatTick(%p) is %p", (value, text) => {
    expect(formatTick(value)).toBe(text);
  });
});

describe("vertex angle label boxes", () => {
  it("are sized for the text the server draws there (one place, a near-whole angle whole)", () => {
    // A 3-4-5 right triangle: the server writes 36.9° and 53.1°, not the rule's 36.87°.
    const marks = polygonInteriorAngleMarks([
      { x: 0, y: 0 },
      { x: 400, y: 0 },
      { x: 400, y: 300 },
    ]);
    expect(marks.map((mark) => mark.text).sort()).toEqual(["36.9°", "53.1°", "90°"]);
  });
});
