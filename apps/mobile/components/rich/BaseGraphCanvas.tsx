import { useId, type ReactNode } from "react";
import { StyleSheet, View } from "react-native";
import Svg, { ClipPath, Defs, G, Rect } from "react-native-svg";

import { SeriesPolylines } from "@/components/rich/GraphCanvas";
import type { BaseWindow } from "@/components/rich/useFunctionPlotState";
import type { DrawnSeries } from "@/components/rich/useInteractiveGraph";
import type { GraphView } from "@/lib/math/graphViewport";

export type GraphFrame = { width: number; height: number; bounds: GraphView };
export type BaseGraph = BaseWindow & {
  render: (frame: GraphFrame) => ReactNode;
  description: string;
  legend?: ReactNode;
};

/** A supplied drawing and the user's functions share a viewport. Only the
 * added functions are sampled from input. A plot label is never evaluated. */
export function BaseGraphCanvas({
  base,
  drawn,
  ...frame
}: GraphFrame & {
  base: BaseGraph;
  drawn: DrawnSeries[];
}) {
  const clip = useId().replace(/:/g, "");
  const { width, height } = frame;
  const { pad } = base;
  return (
    <View style={{ width, height, overflow: "hidden" }} testID="base-graph">
      {base.render(frame)}
      {drawn.length && width > 2 * pad && height > 2 * pad ? (
        <Svg width={width} height={height} style={StyleSheet.absoluteFill} pointerEvents="none">
          <Defs>
            <ClipPath id={clip}>
              <Rect x={pad} y={pad} width={width - pad * 2} height={height - pad * 2} />
            </ClipPath>
          </Defs>
          <G clipPath={`url(#${clip})`}>
            {drawn
              .filter((row) => row.visible && !row.invalid)
              .map((row) => (
                <SeriesPolylines key={row.id} row={row} pad={pad} {...frame} />
              ))}
          </G>
        </Svg>
      ) : null}
    </View>
  );
}
