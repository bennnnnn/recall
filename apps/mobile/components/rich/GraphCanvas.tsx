import Svg, { Circle, G, Polygon, Polyline } from "react-native-svg";

import { CartesianAxes } from "@/components/rich/CartesianAxes";
import { SvgGraphLayers } from "@/components/rich/graphLayers";
import { NO_GRAPH_POINTS, SvgGraphPoints, type GraphPoints } from "@/components/rich/graphPoints";
import { type DrawnSeries } from "@/components/rich/useInteractiveGraph";
import {
  graphPolylinePoints,
  graphXIntercepts,
  interiorVertex,
  mapGraphPoint,
  SHIFTED_VERTEX_MIN,
} from "@/lib/math/graphBlock";
import { xAxisInPi } from "@/lib/math/graphFit";
import { type GraphSpec, graphAxisNames } from "@/lib/math/graphSpec";
import { type GraphLayers } from "@/lib/math/plotGraph";
import { inequalityFillPoints, type GraphCmp } from "@/lib/math/graphExpr";
import { type GraphView } from "@/lib/math/graphViewport";
import { Theme } from "@/lib/theme/colors";

export const GRAPH_AXIS_PAD = 16;
const MAX_MARKED_POINTS = 20;
const INEQUALITY_DASH = "6 5";

type Props = {
  spec: GraphSpec;
  theme: Theme;
  clipId: string;
  width: number;
  height: number;
  bounds: GraphView;
  drawn: DrawnSeries[];
  points?: GraphPoints;
  verticalX?: number;
  /** A server-drawn plot's regions and lines (`lib/math/plotGraph`): its points are all the
   * server's, so the canvas marks none of its own. */
  layers?: GraphLayers;
};

export function GraphCanvas({
  spec,
  theme,
  clipId,
  width,
  height,
  bounds,
  drawn,
  points = NO_GRAPH_POINTS,
  verticalX,
  layers,
}: Props) {
  const isVerticalLine = verticalX != null;
  const visibleSeries = drawn.filter((row) => row.visible);
  const primary = drawn[0];
  const inView = ([x, y]: [number, number]) =>
    x >= bounds.xMin && x <= bounds.xMax && y >= bounds.yMin && y <= bounds.yMax;
  const serverPoints = layers != null;
  const scatterMarkers =
    !serverPoints &&
    !isVerticalLine &&
    visibleSeries.length === 1 &&
    primary.points.length <= MAX_MARKED_POINTS
      ? primary.points.filter(inView).map(([x, y]) => mapGraphPoint(x, y, bounds, width, height, GRAPH_AXIS_PAD))
      : [];
  const vertex =
    !isVerticalLine && visibleSeries.length === 1 ? interiorVertex(primary.points) : null;
  // The fence's own marks name the roots; these dots are for a fence without them.
  const rootMarkers =
    !serverPoints && vertex && !points.marks.length && Math.abs(vertex.y) >= SHIFTED_VERTEX_MIN
      ? graphXIntercepts(primary.points)
          .filter((x) => x >= bounds.xMin && x <= bounds.xMax)
          .slice(0, 3)
          .map((x) => mapGraphPoint(x, 0, bounds, width, height, GRAPH_AXIS_PAD))
      : [];
  const clip = `url(#${clipId})`;
  const frame = { bounds, width, height, pad: GRAPH_AXIS_PAD };

  return (
    <Svg width={width} height={height}>
      <CartesianAxes
        width={width}
        height={height}
        pad={GRAPH_AXIS_PAD}
        bounds={bounds}
        clipId={clipId}
        axisColor={theme.textSecondary}
        labelColor={theme.textSecondary}
        gridColor={theme.border}
        xName={graphAxisNames(spec).x}
        yName={graphAxisNames(spec).y}
        fractionalTicks
        piTicks={xAxisInPi(spec)}
      />
      <G clipPath={clip}>
        {layers ? <SvgGraphLayers layers={layers} part="under" {...frame} theme={theme} /> : null}
        {isVerticalLine ? (
          <Polyline
            points={graphPolylinePoints(
              [
                [verticalX, bounds.yMin],
                [verticalX, bounds.yMax],
              ],
              width,
              height,
              bounds,
              GRAPH_AXIS_PAD,
            )}
            fill="none"
            stroke={theme.primary}
            strokeWidth={2.5}
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        ) : null}
        {visibleSeries.map((row) => (
          <SeriesPolylines key={row.id} row={row} width={width} height={height} bounds={bounds} />
        ))}
        {layers ? <SvgGraphLayers layers={layers} part="over" {...frame} theme={theme} /> : null}
      </G>
      {scatterMarkers.map(({ px, py }, i) => (
        <Circle key={i} cx={px} cy={py} r={4} fill={primary.color} />
      ))}
      {rootMarkers.map(({ px, py }, i) => (
        <Circle key={`root-${i}`} cx={px} cy={py} r={4} fill={theme.danger} />
      ))}
      <SvgGraphPoints points={points} bounds={bounds} width={width} height={height} pad={GRAPH_AXIS_PAD} theme={theme} />
    </Svg>
  );
}

function isStrictInequality(cmp: GraphCmp): boolean {
  return cmp === "<" || cmp === ">";
}

export function SeriesPolylines({
  pad = GRAPH_AXIS_PAD,
  row,
  width,
  height,
  bounds,
}: {
  pad?: number;
  row: DrawnSeries;
  width: number;
  height: number;
  bounds: GraphView;
}) {
  const segs = row.segments?.filter((seg) => seg.length >= 2);
  const curves = segs && segs.length > 1 ? segs : row.points.length >= 2 ? [row.points] : [];
  if (curves.length === 0) return null;
  const dashed = isStrictInequality(row.cmp);
  return (
    <>
      {curves.map((seg, i) => {
        const fill = inequalityFillPoints(seg, bounds.yMin, bounds.yMax, row.cmp);
        return (
          <G key={`${row.id}-${i}`}>
            {fill.length > 0 ? (
              <Polygon
                testID={`graph-shade-${row.id}`}
                points={graphPolylinePoints(fill, width, height, bounds, pad)}
                fill={row.color}
                fillOpacity={0.16}
                stroke="none"
              />
            ) : null}
            <Polyline
              points={graphPolylinePoints(seg, width, height, bounds, pad)}
              fill="none"
              stroke={row.color}
              strokeWidth={2.5}
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeDasharray={dashed ? INEQUALITY_DASH : undefined}
            />
          </G>
        );
      })}
    </>
  );
}
