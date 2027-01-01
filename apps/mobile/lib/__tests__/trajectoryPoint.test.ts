import {
  trajectoryAxisLayout,
  trajectoryBounds,
  trajectoryOriginLabelPosition,
  runsOnATimeAxis,
  trajectoryPointAt,
  type ScreenPoint,
} from "@/lib/math/trajectory";

/** Three points on a right angle: (0,0) → (10,0) → (10,10). Length 20. */
const L_SHAPE: ScreenPoint[] = [
  { px: 0, py: 0 },
  { px: 10, py: 0 },
  { px: 10, py: 10 },
];

describe("trajectoryPointAt", () => {
  it("returns the first point at 0 and the last at 1", () => {
    expect(trajectoryPointAt(L_SHAPE, 0)).toEqual({ px: 0, py: 0 });
    expect(trajectoryPointAt(L_SHAPE, 1)).toEqual({ px: 10, py: 10 });
  });

  it("lands exactly on an interior sample at its own fraction", () => {
    // Index is the clock, so the midpoint of progress is the middle sample —
    // not the halfway point by distance.
    expect(trajectoryPointAt(L_SHAPE, 0.5)).toEqual({ px: 10, py: 0 });
  });

  it("uses elapsed time for unequal intervals on a time axis", () => {
    const pulse = [
      { px: 20, py: 80 },
      { px: 120, py: 0 },
      { px: 320, py: 80 },
    ];
    expect(trajectoryPointAt(pulse, 1 / 3, true)).toEqual(pulse[1]);
    expect(trajectoryPointAt(pulse, 0.5, true)).toEqual({ px: 170, py: 20 });
    expect(trajectoryPointAt(pulse, 2, true)).toEqual(pulse[2]);
    expect(trajectoryPointAt(pulse, 0.5)).toEqual(pulse[1]);
  });

  it("keeps elapsed time across stages that share their boundary instant", () => {
    // 0 to 20 m/s in 5 s, then to rest over the next 20 s: half the clock is 12.5 s.
    const stages = [
      { px: 0, py: 100 },
      { px: 50, py: 0 },
      { px: 50, py: 0 },
      { px: 250, py: 100 },
    ];
    expect(runsOnATimeAxis({ variable: "t" }, stages)).toBe(true);
    expect(trajectoryPointAt(stages, 0.5, true)).toEqual({ px: 125, py: 37.5 });
    const jump = [{ px: 0, py: 5 }, { px: 10, py: 5 }, { px: 10, py: 9 }];
    expect(trajectoryPointAt(jump, 1, true)).toEqual({ px: 10, py: 9 });
    expect(runsOnATimeAxis({ variable: "t", trajectory_type: "parametric" }, stages)).toBe(false);
    expect(runsOnATimeAxis({ variable: "t" }, [...stages].reverse())).toBe(false);
  });

  it("interpolates between neighbouring samples", () => {
    expect(trajectoryPointAt(L_SHAPE, 0.25)).toEqual({ px: 5, py: 0 });
    expect(trajectoryPointAt(L_SHAPE, 0.75)).toEqual({ px: 10, py: 5 });
  });

  it("advances by index, not by distance", () => {
    // Deliberately uneven spacing: a long first leg, a short second one. Equal
    // progress steps must still take equal *index* steps, because the solver
    // sampled at uniform time. Distance-based easing would be wrong physics.
    const uneven: ScreenPoint[] = [
      { px: 0, py: 0 },
      { px: 100, py: 0 },
      { px: 101, py: 0 },
    ];
    expect(trajectoryPointAt(uneven, 0.5)).toEqual({ px: 100, py: 0 });
  });

  it("clamps out-of-range progress instead of reading past the array", () => {
    // A timing callback or an interrupted animation can overshoot; an
    // unclamped index would read undefined and render the dot at NaN.
    expect(trajectoryPointAt(L_SHAPE, 1.4)).toEqual({ px: 10, py: 10 });
    expect(trajectoryPointAt(L_SHAPE, -0.3)).toEqual({ px: 0, py: 0 });
  });

  it("survives degenerate inputs", () => {
    expect(trajectoryPointAt([], 0.5)).toEqual({ px: 0, py: 0 });
    expect(trajectoryPointAt([{ px: 3, py: 4 }], 0.5)).toEqual({ px: 3, py: 4 });
  });
});

describe("trajectoryBounds", () => {
  it("leaves headroom over the apex so the clip cannot flatten it", () => {
    const bounds = trajectoryBounds([
      [0, 0],
      [10, 5],
      [20, 0],
    ]);
    expect(bounds.yMax).toBeCloseTo(5.25, 10);
    // The throw starts on the ground: the x axis stays the plot's bottom edge.
    expect(bounds.yMin).toBe(0);
  });

  it("pads both the crest and the trough of an oscillation", () => {
    const bounds = trajectoryBounds([
      [0, 2],
      [1, -2],
      [2, 2],
    ]);
    expect(bounds.yMax).toBeCloseTo(2.2, 10);
    expect(bounds.yMin).toBeCloseTo(-2.2, 10);
  });
});

describe("trajectoryOriginLabelPosition", () => {
  it("sits below-left of the origin, clear of the first tick on either axis", () => {
    const bounds = trajectoryBounds([
      [0, 0],
      [17.5, 5],
      [35, 0],
    ]);
    const axes = trajectoryAxisLayout(bounds, 312, 220, 40);
    const zero = trajectoryOriginLabelPosition(axes.origin, 7);

    // Right-aligned with the y-axis numbers, left of the axis.
    expect(zero.px + 7).toBeLessThan(axes.origin.px);
    // On the x-axis numbers' baseline.
    expect(zero.py).toBe(axes.xTicks[0].py);
    // The first x tick label (centred on its tick) does not reach it.
    const first = axes.xTicks[0];
    expect(first.px - 7 / 2).toBeGreaterThan(zero.px + 7);
  });
});
