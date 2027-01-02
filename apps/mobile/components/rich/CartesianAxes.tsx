import { ClipPath, Defs, Line, Rect, Text as SvgText } from "react-native-svg";

import {
  formatAxisNumber,
  graphAxisTicks,
  mapGraphPoint,
} from "@/lib/math/graphBlock";
import { formatPiTickW, piTicksW, tickCountW } from "@/lib/math/graphWorklets";
import { Weight } from "@/lib/theme/type";

type Bounds = {
  xMin: number;
  xMax: number;
  yMin: number;
  yMax: number;
};

type Props = {
  width: number;
  height: number;
  pad: number;
  bounds: Bounds;
  clipId: string;
  axisColor: string;
  labelColor: string;
  gridColor: string;
  xName: string;
  yName: string;
  /** Label x in multiples of π (an x-range given as 0…2π). */
  piTicks?: boolean;
};

const TICK_FONT = 11;

// Leave the entire signed tick on the canvas as either axis approaches an edge.
function tickWidth(label: string) {
  return label.length * TICK_FONT * 0.72;
}

/** Where the y labels stand from their axis: one side for all of them, the widest's. */
function yLabelSide(ticks: number[], axisX: number): { dx: number; anchor: "start" | "end" } {
  const labels = ticks.filter((n) => Math.abs(n) >= 1e-9).map((n) => formatAxisNumber(n, true));
  const fits = axisX >= Math.max(0, ...labels.map(tickWidth)) + 6;
  return fits ? { dx: -6, anchor: "end" } : { dx: 6, anchor: "start" };
}

/** Grid, axes, and even tick labels for a function/trajectory plot. */
export function CartesianAxes({
  width,
  height,
  pad,
  bounds,
  clipId,
  axisColor,
  labelColor,
  gridColor,
  xName,
  yName,
  piTicks = false,
}: Props) {
  const innerW = width - pad * 2;
  const innerH = height - pad * 2;
  const origin = mapGraphPoint(0, 0, bounds, width, height, pad);
  const yAxisX = Math.max(pad, Math.min(width - pad, origin.px));
  const xAxisY = Math.max(pad, Math.min(height - pad, origin.py));
  const xTicks = piTicks
    ? piTicksW(bounds.xMin, bounds.xMax)
    : graphAxisTicks(bounds.xMin, bounds.xMax, tickCountW(bounds.xMin, bounds.xMax), true);
  const xLabel = (n: number) => (piTicks ? formatPiTickW(n) : formatAxisNumber(n, true));
  const yTicks = graphAxisTicks(
    bounds.yMin,
    bounds.yMax,
    tickCountW(bounds.yMin, bounds.yMax),
    true,
  );
  const side = yLabelSide(yTicks, yAxisX);

  return (
    <>
      <Defs>
        <ClipPath id={clipId}>
          <Rect x={pad} y={pad} width={innerW} height={innerH} />
        </ClipPath>
      </Defs>
      {xTicks.map((n) => {
        if (Math.abs(n) < 1e-9) return null;
        const { px } = mapGraphPoint(n, 0, bounds, width, height, pad);
        return (
          <Line
            key={`gx-${n}`}
            x1={px}
            y1={pad}
            x2={px}
            y2={height - pad}
            stroke={gridColor}
            strokeWidth={1}
          />
        );
      })}
      {yTicks.map((n) => {
        if (Math.abs(n) < 1e-9) return null;
        const { py } = mapGraphPoint(0, n, bounds, width, height, pad);
        return (
          <Line
            key={`gy-${n}`}
            x1={pad}
            y1={py}
            x2={width - pad}
            y2={py}
            stroke={gridColor}
            strokeWidth={1}
          />
        );
      })}
      <Line
        x1={yAxisX}
        y1={pad}
        x2={yAxisX}
        y2={height - pad}
        stroke={axisColor}
        strokeWidth={1.25}
      />
      <Line
        x1={pad}
        y1={xAxisY}
        x2={width - pad}
        y2={xAxisY}
        stroke={axisColor}
        strokeWidth={1.25}
      />
      {xTicks.map((n) => {
        if (Math.abs(n) < 1e-9) return null;
        const { px } = mapGraphPoint(n, 0, bounds, width, height, pad);
        const label = xLabel(n);
        const half = tickWidth(label) / 2;
        return (
          <SvgText
            key={`lx-${n}`}
            x={Math.min(width - half, Math.max(half, px))}
            y={xAxisY + 16}
            fill={labelColor}
            fontSize={TICK_FONT}
            {...Weight.regular}
            textAnchor="middle"
          >
            {label}
          </SvgText>
        );
      })}
      {yTicks.map((n) => {
        if (Math.abs(n) < 1e-9) return null;
        const { py } = mapGraphPoint(0, n, bounds, width, height, pad);
        if (py < pad + 12) return null;
        return (
          <SvgText
            key={`ly-${n}`}
            x={yAxisX + side.dx}
            y={py + 4}
            fill={labelColor}
            fontSize={TICK_FONT}
            {...Weight.regular}
            textAnchor={side.anchor}
          >
            {formatAxisNumber(n, true)}
          </SvgText>
        );
      })}
      {bounds.xMin <= 0 && bounds.xMax >= 0 && bounds.yMin <= 0 && bounds.yMax >= 0 ? (
        <SvgText
          x={origin.px + 10}
          y={origin.py + 16}
          fill={labelColor}
          fontSize={TICK_FONT}
          {...Weight.regular}
          textAnchor="start"
        >
          0
        </SvgText>
      ) : null}
      <SvgText
        x={width - pad}
        y={xAxisY - 6}
        fill={labelColor}
        fontSize={TICK_FONT}
        {...Weight.regular}
        textAnchor="end"
      >
        {xName}
      </SvgText>
      <SvgText
        x={yAxisX > width / 2 ? yAxisX : Math.max(yAxisX - TICK_FONT, 2)}
        y={pad - 2}
        fill={labelColor}
        fontSize={TICK_FONT}
        {...Weight.regular}
        textAnchor={yAxisX > width / 2 ? "end" : "start"}
      >
        {yName}
      </SvgText>
    </>
  );
}
