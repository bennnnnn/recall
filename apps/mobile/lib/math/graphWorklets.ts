/**
 * Graph viewport and tick math that also runs on the UI thread. Reanimated does
 * not workletize imported functions, so every function here carries the
 * directive and the module imports nothing. They are plain pure functions too:
 * the JS thread takes the view clamp, zoom, pan and unmap and the tick step and
 * count from here, and mapGraphPoint calls mapPointW. formatTickW still has a JS
 * twin in graphBlock.ts (formatTickW snaps within 1e-9 of a whole number), so
 * graphAxisTicks walks evenTicksW with its own label.
 */

export type GraphViewW = {
  xMin: number;
  xMax: number;
  yMin: number;
  yMax: number;
};

const MIN_SPAN_W = 0.002;
const MAX_SPAN_W = 1e4;

/** Keep axis chrome visible when panning moves the mathematical origin off-screen. */
export function dockAxisW(value: number, low: number, high: number): number {
  "worklet";
  if (!Number.isFinite(value)) return low;
  return Math.min(high, Math.max(low, value));
}

export function clampGraphViewW(view: GraphViewW, home?: GraphViewW): GraphViewW {
  "worklet";
  let { xMin, xMax, yMin, yMax } = view;
  if (
    !(xMax > xMin) ||
    !(yMax > yMin) ||
    !Number.isFinite(xMax - xMin) ||
    !Number.isFinite(yMax - yMin)
  ) {
    // defaultInteractiveBounds(1.7)
    return { xMin: -6, xMax: 6, yMin: -6 / 1.7, yMax: 6 / 1.7 };
  }
  const xSpan = xMax - xMin;
  const ySpan = yMax - yMin;
  const cx = (xMin + xMax) / 2;
  const cy = (yMin + yMax) / 2;
  let scale = 1;
  const minSpan = Math.min(xSpan, ySpan);
  const maxSpan = Math.max(xSpan, ySpan);
  // The supplied data window must be reachable at every gesture commit.
  // Extend only the limit its spans exceed. Free graphing keeps both defaults.
  const homeX = home ? home.xMax - home.xMin : xSpan;
  const homeY = home ? home.yMax - home.yMin : ySpan;
  const floor = home ? Math.min(MIN_SPAN_W, homeX, homeY) : MIN_SPAN_W;
  const ceiling = home ? Math.max(MAX_SPAN_W, homeX, homeY) : MAX_SPAN_W;
  if (minSpan < floor) scale = floor / minSpan;
  if (maxSpan * scale > ceiling) scale = ceiling / maxSpan;
  if (scale === 1) return view;
  return {
    xMin: cx - (xSpan * scale) / 2,
    xMax: cx + (xSpan * scale) / 2,
    yMin: cy - (ySpan * scale) / 2,
    yMax: cy + (ySpan * scale) / 2,
  };
}

/** Pinch scale > 1 zooms in (smaller world window) around a data-space focal point. */
export function zoomGraphViewW(
  start: GraphViewW,
  scale: number,
  focalX: number,
  focalY: number,
  home?: GraphViewW,
): GraphViewW {
  "worklet";
  const s = Number.isFinite(scale) && scale > 0 ? scale : 1;
  return clampGraphViewW({
    xMin: focalX - (focalX - start.xMin) / s,
    xMax: focalX + (start.xMax - focalX) / s,
    yMin: focalY - (focalY - start.yMin) / s,
    yMax: focalY + (start.yMax - focalY) / s,
  }, home);
}

/** Drag right moves the plane with the finger (x window shifts left). */
export function panGraphViewW(
  start: GraphViewW,
  dxPx: number,
  dyPx: number,
  width: number,
  height: number,
  pad: number,
): GraphViewW {
  "worklet";
  const innerW = width - pad * 2;
  const innerH = height - pad * 2;
  if (!(innerW > 0) || !(innerH > 0)) return start;
  const xSpan = start.xMax - start.xMin;
  const ySpan = start.yMax - start.yMin;
  const dx = (-dxPx / innerW) * xSpan;
  const dy = (dyPx / innerH) * ySpan;
  return {
    xMin: start.xMin + dx,
    xMax: start.xMax + dx,
    yMin: start.yMin + dy,
    yMax: start.yMax + dy,
  };
}

export function mapPointW(
  x: number,
  y: number,
  bounds: GraphViewW,
  width: number,
  height: number,
  pad: number,
): { px: number; py: number } {
  "worklet";
  const innerW = width - pad * 2;
  const innerH = height - pad * 2;
  const px = pad + ((x - bounds.xMin) / (bounds.xMax - bounds.xMin || 1)) * innerW;
  const py = pad + innerH - ((y - bounds.yMin) / (bounds.yMax - bounds.yMin || 1)) * innerH;
  return { px, py };
}

export function unmapPointW(
  px: number,
  py: number,
  bounds: GraphViewW,
  width: number,
  height: number,
  pad: number,
): { x: number; y: number } {
  "worklet";
  const innerW = width - pad * 2;
  const innerH = height - pad * 2;
  const x = bounds.xMin + ((px - pad) / (innerW || 1)) * (bounds.xMax - bounds.xMin);
  const y = bounds.yMax - ((py - pad) / (innerH || 1)) * (bounds.yMax - bounds.yMin);
  return { x, y };
}

function niceStepW(raw: number): number {
  "worklet";
  if (!(raw > 0) || !Number.isFinite(raw)) return 1;
  const exp = Math.floor(Math.log10(raw));
  const mag = 10 ** exp;
  const f = raw / mag;
  const nf = f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10;
  return nf * mag;
}

/** Enough ticks that a ±6 window still labels every integer. */
export function tickCountW(min: number, max: number): number {
  "worklet";
  const span = max - min;
  if (!(span > 0) || !Number.isFinite(span)) return 7;
  return Math.min(13, Math.max(7, Math.ceil(span) + 1));
}

export function formatTickW(n: number): string {
  "worklet";
  if (!Number.isFinite(n)) return "";
  const rounded = Math.round(n);
  if (Math.abs(n - rounded) < 1e-9) return Object.is(rounded, -0) ? "0" : String(rounded);
  return Object.is(n, -0) ? "0" : String(Number(n.toPrecision(12)));
}

/** Most ticks a π axis labels: "3π/2" is wider than "3". */
const PI_TICK_MAX = 7;

/**
 * Even ticks inside a view window (e.g. −6, −4, …, 6), about `maxCount` of them; a tick
 * whose label (`labelOf`) repeats an earlier one is dropped.
 */
export function evenTicksW(
  min: number,
  max: number,
  maxCount: number,
  labelOf: (n: number) => string,
): number[] {
  "worklet";
  if (!Number.isFinite(min) || !Number.isFinite(max) || max <= min) return [];
  const step = niceStepW((max - min) / Math.max(1, maxCount - 1));
  if (!Number.isFinite(step) || step <= 0) return [];
  const start = Math.ceil((min - 1e-12) / step) * step;
  const ticks: number[] = [];
  const seen = new Set<string>();
  // Extreme finite viewports can round v + step back to v. Keep drawing
  // bounded even when floating-point precision cannot resolve another tick.
  for (let v = start, count = 0; count < 64 && v <= max + step * 1e-9; v += step, count += 1) {
    const n = Math.abs(v) < step * 1e-9 ? 0 : Number(v.toPrecision(12));
    if (n < min - 1e-9 || n > max + 1e-9) continue;
    const key = labelOf(n);
    if (seen.has(key)) continue;
    seen.add(key);
    ticks.push(n);
  }
  return ticks;
}

/** Even ticks inside a view window, labelled as the UI thread labels them. */
export function axisTicksW(min: number, max: number): number[] {
  "worklet";
  return evenTicksW(min, max, tickCountW(min, max), formatTickW);
}

/**
 * Ticks at multiples of π (π/4, π/2, π, 2π…) for an x-range the learner gave in π
 * ("from 0 to 2π"). A window narrower than π/2 falls back to even ticks.
 */
export function piTicksW(min: number, max: number): number[] {
  "worklet";
  const span = max - min;
  if (!(span >= Math.PI / 2) || !Number.isFinite(span)) return axisTicksW(min, max);
  let step = Math.PI / 4;
  while (Math.floor(max / step + 1e-9) - Math.ceil(min / step - 1e-9) + 1 > PI_TICK_MAX) step *= 2;
  const ticks: number[] = [];
  for (let k = Math.ceil(min / step - 1e-9); k * step <= max + 1e-9; k += 1) ticks.push(k * step);
  return ticks;
}

/** ``π/2``, ``π``, ``3π/2``, ``-π``: a tick from piTicksW as written in class. */
export function formatPiTickW(n: number): string {
  "worklet";
  for (const denominator of [1, 2, 4, 8]) {
    const numerator = Math.round((n / Math.PI) * denominator);
    if (Math.abs((n / Math.PI) * denominator - numerator) > 1e-6) continue;
    if (numerator === 0) return "0";
    const coefficient =
      numerator === 1 ? "π" : numerator === -1 ? "-π" : `${numerator}π`;
    return denominator === 1 ? coefficient : `${coefficient}/${denominator}`;
  }
  return formatTickW(n);
}

/** Short "(2.5, 6.25)" callout formatting — 2 decimals max, trailing zeros trimmed. */
export function formatShortW(n: number): string {
  "worklet";
  if (!Number.isFinite(n)) return "";
  const r = Math.round(n * 100) / 100;
  return Object.is(r, -0) ? "0" : String(r);
}

/** Nearest sampled point to a data-space x, or null when the series is empty. */
export function nearestSampleW(
  points: [number, number][],
  x: number,
): { x: number; y: number; index: number } | null {
  "worklet";
  let best: { x: number; y: number; index: number } | null = null;
  let bestDist = Infinity;
  for (let i = 0; i < points.length; i += 1) {
    const [px, py] = points[i];
    if (!Number.isFinite(px) || !Number.isFinite(py)) continue;
    const dist = Math.abs(px - x);
    if (dist < bestDist) {
      bestDist = dist;
      best = { x: px, y: py, index: i };
    }
  }
  return best;
}

/** Pick the curve sample nearest the finger in screen space. */
export function nearestTraceSampleW(
  series: readonly { visible: boolean; color: string; points: [number, number][] }[],
  fingerPx: number,
  fingerPy: number,
  bounds: GraphViewW,
  width: number,
  height: number,
  pad: number,
  maxDistancePx = 28,
): {
  px: number;
  py: number;
  x: number;
  y: number;
  index: number;
  seriesIndex: number;
  color: string;
} | null {
  "worklet";
  const finger = unmapPointW(fingerPx, fingerPy, bounds, width, height, pad);
  let best: {
    px: number;
    py: number;
    x: number;
    y: number;
    index: number;
    seriesIndex: number;
    color: string;
  } | null = null;
  let bestDistanceSquared = maxDistancePx * maxDistancePx;
  for (let seriesIndex = 0; seriesIndex < series.length; seriesIndex += 1) {
    const row = series[seriesIndex];
    if (!row.visible || row.points.length === 0) continue;
    const snap = nearestSampleW(row.points, finger.x);
    if (!snap) continue;
    const { px, py } = mapPointW(snap.x, snap.y, bounds, width, height, pad);
    const dx = px - fingerPx;
    const dy = py - fingerPy;
    const distanceSquared = dx * dx + dy * dy;
    if (distanceSquared > bestDistanceSquared) continue;
    bestDistanceSquared = distanceSquared;
    best = { ...snap, px, py, seriesIndex, color: row.color };
  }
  return best;
}

/** Room between a marked point's dot and its label. */
const MARK_LABEL_GAP_W = 6;

/**
 * Where a marked point's label is set (its left end and baseline): above and to the
 * right of the dot, moved to the left or below when that would leave the plot.
 */
export function markLabelW(
  px: number,
  py: number,
  textWidth: number,
  textHeight: number,
  width: number,
  height: number,
  pad: number,
): { x: number; y: number } {
  "worklet";
  const gap = MARK_LABEL_GAP_W;
  let x = px + gap;
  if (x + textWidth > width - pad) x = px - gap - textWidth;
  x = Math.max(pad, x);
  let y = py - gap;
  if (y - textHeight < pad) y = py + gap + textHeight;
  return { x, y: Math.min(y, height - pad) };
}
