import {
  expandBoundsForAxes,
  formatAxisNumber,
  graphAxisTicks,
  graphBounds,
  mapGraphPoint,
} from "@/lib/math/graphBlock";
import { tickCountW } from "@/lib/math/graphWorklets";

/**
 * Geometry for the played-back trajectory dot.
 *
 * Split out of the component so it is a plain function the `lib` jest project
 * can assert directly. Inside the chart it runs in a Reanimated worklet on the
 * UI thread, hence the directive — a plain JS call from a worklet throws.
 */

export type ScreenPoint = { px: number; py: number };

/** Close the shaded area on the horizontal axis without adding any
 * fictitious samples to the playback path, including during compression. */
export function areaToAxis(points: ScreenPoint[], axisY: number): ScreenPoint[] {
  if (points.length < 2) return [];
  return [
    { px: points[0].px, py: axisY },
    ...points,
    { px: points[points.length - 1].px, py: axisY },
  ];
}

type TrajectoryBounds = {
  xMin: number;
  xMax: number;
  yMin: number;
  yMax: number;
};

type TrajectoryAxisLabel = {
  value: number;
  text: string;
  px: number;
  py: number;
};

type TrajectoryAxisLayout = {
  origin: ScreenPoint;
  xAxisY: number;
  yAxisX: number;
  xTicks: TrajectoryAxisLabel[];
  yTicks: TrajectoryAxisLabel[];
};

/** Headroom above the highest sample and below the lowest, as a share of the range. */
const TRAJECTORY_Y_PAD = 0.05;

/**
 * The chart's world window: the samples plus both axes, with a little room
 * past the curve's extremes.
 *
 * Without it the apex of a throw, or the crest and trough of an oscillation,
 * sits exactly on the plot edge and the clip shaves the curve flat there. A
 * bound that is the axis itself (a throw from the ground) is left alone, so
 * the x axis stays at the bottom of the plot.
 */
export function trajectoryBounds(points: [number, number][]): TrajectoryBounds {
  const bounds = expandBoundsForAxes(graphBounds(points), { pad: false });
  const span = bounds.yMax - bounds.yMin;
  return {
    ...bounds,
    yMax: bounds.yMax > 0 ? bounds.yMax + span * TRAJECTORY_Y_PAD : bounds.yMax,
    yMin: bounds.yMin < 0 ? bounds.yMin - span * TRAJECTORY_Y_PAD : bounds.yMin,
  };
}

/**
 * Where the shared "0" goes: below-left of the origin, right-aligned with the
 * y-axis numbers and on the x-axis numbers' baseline — the corner both axes
 * read from, clear of the first tick on either.
 */
export function trajectoryOriginLabelPosition(
  origin: ScreenPoint,
  labelWidth: number,
): ScreenPoint {
  return { px: Math.max(4, origin.px - 6 - Math.max(0, labelWidth)), py: origin.py + 16 };
}

/** Put the horizontal caption in its own band below the plotted motion. */
export function trajectoryAxisCaptionPosition(
  labelWidth: number,
  width: number,
  height: number,
  pad: number,
): ScreenPoint {
  return {
    px: Math.max(4, width - pad - Math.max(0, labelWidth)),
    py: height - 4,
  };
}

/**
 * Static trajectory-axis geometry shared by the native Skia renderer and its
 * tests. Text anchoring is applied by the renderer after measuring the font;
 * these coordinates remain the exact mathematical tick positions.
 */
export function trajectoryAxisLayout(
  bounds: TrajectoryBounds,
  width: number,
  height: number,
  pad = 28,
): TrajectoryAxisLayout {
  const origin = mapGraphPoint(0, 0, bounds, width, height, pad);
  const xTicks = graphAxisTicks(
    bounds.xMin,
    bounds.xMax,
    tickCountW(bounds.xMin, bounds.xMax),
    true,
  )
    .filter((value) => Math.abs(value) >= 1e-9)
    .map((value) => {
      const { px } = mapGraphPoint(value, 0, bounds, width, height, pad);
      return { value, text: formatAxisNumber(value, true), px, py: origin.py + 16 };
    });
  const yTicks = graphAxisTicks(
    bounds.yMin,
    bounds.yMax,
    tickCountW(bounds.yMin, bounds.yMax),
    true,
  )
    .filter((value) => Math.abs(value) >= 1e-9)
    .map((value) => {
      const { py } = mapGraphPoint(0, value, bounds, width, height, pad);
      return { value, text: formatAxisNumber(value, true), px: origin.px - 6, py: py + 4 };
    })
    .filter((tick) => tick.py - 4 >= pad + 12);
  return {
    origin,
    xAxisY: origin.py,
    yAxisX: origin.px,
    xTicks,
    yTicks,
  };
}

/**
 * Whether the samples run forward along a time axis. Each stage of a motion repeats the
 * instant the one before it ended on, so two samples may share a time; none goes back.
 */
export function runsOnATimeAxis(
  spec: { variable?: string; trajectory_type?: string },
  points: readonly ScreenPoint[],
): boolean {
  return (
    spec.variable === "t" &&
    spec.trajectory_type !== "parametric" &&
    points.length > 1 &&
    points[points.length - 1].px > points[0].px &&
    points.every((point, i) => !i || point.px >= points[i - 1].px)
  );
}

/**
 * Position along the sampled path at `progress` (0 → 1).
 *
 * Parametric paths and simulation tracks use uniform time steps. On a time
 * axis, sample spacing may vary across phases. Interpolate by horizontal
 * position so a short phase takes its stated share of the playback.
 *
 * Progress is clamped: a spring or an interrupted timing can overshoot, and an
 * out-of-range index would read `undefined` and render the dot at NaN.
 */
export function trajectoryPointAt(
  points: readonly ScreenPoint[],
  progress: number,
  timeAxis = false,
): ScreenPoint {
  "worklet";
  const last = points.length - 1;
  if (last < 0) return { px: 0, py: 0 };
  if (last === 0) return points[0];
  const clamped = progress < 0 ? 0 : progress > 1 ? 1 : progress;
  if (timeAxis) {
    const px = points[0].px + clamped * (points[last].px - points[0].px);
    let start = 0;
    let end = last;
    while (end - start > 1) {
      const mid = Math.floor((start + end) / 2);
      if (points[mid].px <= px) start = mid;
      else end = mid;
    }
    const left = points[start];
    const right = points[end];
    const width = right.px - left.px;
    const fraction = width > 0 ? (px - left.px) / width : 1;
    return { px, py: left.py + fraction * (right.py - left.py) };
  }
  const at = clamped * last;
  const lo = Math.floor(at);
  const hi = lo + 1 > last ? last : lo + 1;
  const frac = at - lo;
  const a = points[lo];
  const b = points[hi];
  return {
    px: a.px + (b.px - a.px) * frac,
    py: a.py + (b.py - a.py) * frac,
  };
}
