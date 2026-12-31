import { Suspense, useCallback, useId, useMemo } from "react";
import { useTranslation } from "react-i18next";
import { StyleSheet, Text, View } from "react-native";

import type { GraphFrame } from "@/components/rich/BaseGraphCanvas";
import { InteractiveFunctionPlot } from "@/components/rich/InteractiveFunctionPlot";
import { GraphCanvas, GRAPH_AXIS_PAD } from "@/components/rich/GraphCanvas";
import { PLOT_DASH, PLOT_HEIGHT, plotColor, plotStroke } from "@/components/rich/plotPaint";
import { SkiaGraphCanvasLazy, SkiaGraphLayersLazy } from "@/components/rich/skia/SkiaGraphCanvasLazy";
import { useSkiaGraphViewport } from "@/components/rich/useSkiaGraphViewport";
import { type GraphView } from "@/lib/math/graphViewport";
import { plotDrawing, type PlotDrawing } from "@/components/rich/plotDrawing";
import { plotAxes, plotDescription, plotHeight, type PlotGraph } from "@/lib/math/plotGraph";
import { isSkiaAvailable } from "@/lib/skiaAvailability";
import { Space } from "@/lib/theme/space";
import { type Theme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";

type Canvas = {
  graph: PlotGraph;
  drawing: PlotDrawing;
  bounds: GraphView;
  width: number;
  height: number;
  theme: Theme;
};

/** The explorer owns the viewport. The drawing follows its supplied bounds. */
function SkiaPlot({ graph, drawing, bounds, width, height, theme }: Canvas) {
  const still = useCallback(() => {}, []);
  const viewport = useSkiaGraphViewport({
    width,
    height,
    pad: GRAPH_AXIS_PAD,
    initialView: bounds,
    onCommit: still,
  });
  const frame = { bounds: viewport.bounds, width, height, pad: GRAPH_AXIS_PAD };
  return (
    <View style={{ width, height }}>
      <SkiaGraphCanvasLazy
        drawn={drawing.drawn}
        points={drawing.points}
        xName={graph.xLabel}
        yName={graph.yLabel}
        width={width}
        height={height}
        pad={GRAPH_AXIS_PAD}
        theme={theme}
        viewport={viewport}
        testID="plot-graph-skia"
      />
      <SkiaGraphLayersLazy layers={drawing.layers} frame={frame} theme={theme} />
    </View>
  );
}

function Legend({ drawing, theme }: { drawing: PlotDrawing; theme: Theme }) {
  if (!drawing.legend.length) return null;
  return (
    <View style={styles.legend} testID="plot-legend">
      {drawing.legend.map((row, i) => {
        const stroke =
          row.role === "curve"
            ? { color: plotColor(theme, row.color), width: 2.5 }
            : plotStroke(theme, row.role, row.color);
        const dashed = row.role !== "curve" && PLOT_DASH[row.role] != null;
        return (
          <View key={`legend-${i}`} style={styles.row}>
            <View
              style={[
                styles.swatch,
                { borderColor: stroke.color, borderTopWidth: stroke.width, borderStyle: dashed ? "dashed" : "solid" },
              ]}
            />
            <Text style={[styles.text, { color: theme.text }]}>{row.label}</Text>
          </View>
        );
      })}
    </View>
  );
}

/**
 * A server-drawn plot: the function graph's own canvas (Skia where linked, else SVG) on the
 * server's window, its layers and points the server's, and a legend of its equations.
 */
export function PlotGraphCard({ graph, width, theme }: { graph: PlotGraph; width: number; theme: Theme }) {
  const { t } = useTranslation();
  const axes = useMemo(() => plotAxes(graph), [graph]);
  const drawing = useMemo(() => plotDrawing(graph, theme), [graph, theme]);
  const label = plotDescription(graph) ||
    t("rich.graph_card_a11y", { expr: `${graph.yLabel}(${graph.xLabel})` });
  const base = useMemo(() => ({
    bounds: { xMin: graph.xMin, xMax: graph.xMax, yMin: graph.yMin, yMax: graph.yMax },
    heightAt: (measured: number) => plotHeight(graph, measured, GRAPH_AXIS_PAD, PLOT_HEIGHT),
    pad: GRAPH_AXIS_PAD,
    equal: graph.equal,
    usedColors: [...graph.curves, ...graph.lines, ...graph.points, ...graph.regions]
      .map(item => plotColor(theme, item.color)),
    legend: <Legend drawing={drawing} theme={theme} />,
    render: (frame: GraphFrame) => (
      <PlotCanvas {...frame} graph={graph} drawing={drawing} theme={theme} label={label} />
    ),
  }), [drawing, graph, label, theme]);
  return <InteractiveFunctionPlot spec={axes} base={base} chartWidth={width} theme={theme} />;
}

function PlotCanvas({ graph, width, height, bounds, theme, drawing, label }: Canvas & { label: string }) {
  const clipId = useId();
  const axes = plotAxes(graph);
  const svg = (
    <GraphCanvas
      spec={axes}
      theme={theme}
      clipId={clipId}
      width={width}
      height={height}
      bounds={bounds}
      drawn={drawing.drawn}
      points={drawing.points}
      layers={drawing.layers}
    />
  );
  return (
    <View style={[styles.card, { width }]} testID="plot-graph">
      <View accessible accessibilityRole="image" accessibilityLabel={label}>
        {isSkiaAvailable() ? (
          <Suspense fallback={svg}>
            <SkiaPlot graph={graph} drawing={drawing} bounds={bounds} width={width} height={height} theme={theme} />
          </Suspense>
        ) : (
          svg
        )}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { alignSelf: "center" },
  legend: { marginTop: Space.xxs, paddingHorizontal: GRAPH_AXIS_PAD, gap: 2 },
  row: { flexDirection: "row", alignItems: "center", gap: Space.xs },
  swatch: { width: 18, height: 0 },
  text: { ...Type.secondary },
});
