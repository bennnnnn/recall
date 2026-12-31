/**
 * The full-screen function plot: a sheet with a drag handle and a close
 * button over a pinch-and-pan plot (Skia when it is available, SVG
 * otherwise), with the series editor under it.
 */
import { Suspense, useMemo, type ReactNode } from "react";
import { ActivityIndicator, StyleSheet, View, type LayoutChangeEvent } from "react-native";
import { GestureDetector, GestureHandlerRootView } from "react-native-gesture-handler";
import Animated from "react-native-reanimated";
import { useTranslation } from "react-i18next";

import { GraphCanvas, GRAPH_AXIS_PAD } from "@/components/rich/GraphCanvas";
import { type GraphPoints } from "@/components/rich/graphPoints";
import { SkiaGraphCanvasLazy } from "@/components/rich/skia/SkiaGraphCanvasLazy";
import { type DrawnSeries, useGraphViewport } from "@/components/rich/useInteractiveGraph";
import { useSkiaGraphViewport } from "@/components/rich/useSkiaGraphViewport";
import { xAxisInPi } from "@/lib/math/graphFit";
import { type GraphSpec, graphAxisNames } from "@/lib/math/graphSpec";
import { defaultInteractiveBounds } from "@/lib/math/graphViewport";
import { Radius } from "@/lib/theme/radius";
import { useReduceMotion } from "@/lib/theme/reduceMotion";
import { Space } from "@/lib/theme/space";
import { Theme } from "@/lib/theme/colors";
import { HeaderButton } from "@/ui/controls/HeaderButton";
import { useKeyboardHeight } from "@/ui/hooks/useKeyboardHeight";
import { FullScreenModal } from "@/ui/overlay/FullScreenModal";
import { useSheetPanDismiss } from "@/ui/overlay/useSheetPanDismiss";

export const MODAL_PLOT_MIN = 200;

export function ExplorerModal({
  open,
  onClose,
  theme,
  insets,
  spec,
  clipId,
  plot,
  onPlotLayout,
  bounds,
  gesture,
  drawn,
  points,
  verticalX,
  editor,
  canvas,
  skia,
  initialView,
  onCommitBounds,
}: {
  open: boolean;
  onClose: () => void;
  theme: Theme;
  insets: { top: number; bottom: number };
  spec: GraphSpec;
  clipId: string;
  plot: { width: number; height: number };
  onPlotLayout: (e: LayoutChangeEvent) => void;
  bounds: ReturnType<typeof defaultInteractiveBounds>;
  gesture: ReturnType<typeof useGraphViewport>["gesture"];
  drawn: DrawnSeries[];
  points: GraphPoints;
  verticalX?: number;
  editor: ReactNode;
  canvas?: ReactNode;
  skia: boolean;
  initialView: ReturnType<typeof defaultInteractiveBounds>;
  onCommitBounds: (next: ReturnType<typeof defaultInteractiveBounds>) => void;
}) {
  const { t } = useTranslation();
  const styles = useMemo(() => makeExplorerModalStyles(theme), [theme]);
  const reduceMotion = useReduceMotion();
  const { pan, panStyle } = useSheetPanDismiss(open, reduceMotion, onClose);
  // No window resizes for the keyboard on Android, a Modal included: it covered the fields
  // (S23, 2026-11-09). The sheet lifts its bottom above it; the plot gives up the height.
  const keyboardHeight = useKeyboardHeight(open);
  // Opened again, the explorer starts on its fitted window, not where the last pinch left it.
  const viewArgs = { initialView, resetKey: open, onCommit: onCommitBounds };
  const skiaViewport = useSkiaGraphViewport({ width: plot.width, height: plot.height, pad: GRAPH_AXIS_PAD, ...viewArgs });

  return (
    <FullScreenModal
      visible={open}
      transparent
      animationType="slide"
      onRequestClose={onClose}
    >
      {open ? (
        <GestureHandlerRootView
          style={[styles.modalRoot, styles.modalBackdrop]}
          testID="graph-modal-backdrop"
        >
          <View style={styles.modalRoot} testID="graph-modal-keyboard-host">
            <Animated.View
              testID="graph-modal-sheet"
              style={[
                styles.modalSheet,
                {
                  backgroundColor: theme.elevated,
                  marginTop: Math.max(insets.top, Space.sm),
                  paddingBottom: Math.max(insets.bottom, keyboardHeight),
                },
                panStyle,
              ]}
            >
              <GestureDetector gesture={pan}>
                <View style={styles.modalToolbar} testID="graph-sheet-handle">
                  <View style={styles.handle} />
                  <HeaderButton
                    icon="close"
                    onPress={onClose}
                    testID="graph-close"
                    accessibilityLabel={t("common.close")}
                    style={styles.closeBtn}
                  />
                </View>
              </GestureDetector>
              {skia ? (
                // Own the native touch surface here, just like the SVG
                // fallback below. Keeping the detector inside a box-only
                // parent made the parent swallow every pinch and pan.
                <GestureDetector gesture={skiaViewport.gesture}>
                  <View
                    collapsable={false}
                    pointerEvents="box-only"
                    accessible
                    accessibilityLabel={t("rich.graph_plot_a11y")}
                    testID="graph-interaction-surface"
                    onLayout={onPlotLayout}
                    style={styles.modalPlot}
                  >
                    <Suspense
                      fallback={
                        <View style={styles.skiaLoading}>
                          <ActivityIndicator color={theme.textSecondary} />
                        </View>
                      }
                    >
                      <SkiaGraphCanvasLazy
                        drawn={drawn}
                        points={points}
                        verticalX={verticalX}
                        xName={graphAxisNames(spec).x}
                        yName={graphAxisNames(spec).y}
                        xInPi={xAxisInPi(spec)}
                        width={plot.width}
                        height={plot.height}
                        pad={GRAPH_AXIS_PAD}
                        theme={theme}
                        viewport={skiaViewport}
                      />
                    </Suspense>
                  </View>
                </GestureDetector>
              ) : (
                <GestureDetector gesture={gesture}>
                  <View
                    collapsable={false}
                    pointerEvents="box-only"
                    accessible
                    accessibilityLabel={t("rich.graph_plot_a11y")}
                    onLayout={onPlotLayout}
                    style={styles.modalPlot}
                  >
                    {canvas ?? <GraphCanvas
                      spec={spec}
                      theme={theme}
                      clipId={clipId}
                      width={plot.width}
                      height={plot.height}
                      bounds={bounds}
                      drawn={drawn}
                      points={points}
                      verticalX={verticalX}
                    />}
                  </View>
                </GestureDetector>
              )}
              {editor}
            </Animated.View>
          </View>
        </GestureHandlerRootView>
      ) : null}
    </FullScreenModal>
  );
}

const makeExplorerModalStyles = (theme: Theme) =>
  StyleSheet.create({
    modalRoot: {
      flex: 1,
    },
    modalBackdrop: {
      backgroundColor: theme.scrim,
    },
    modalSheet: {
      flex: 1,
      borderTopLeftRadius: Radius.sheet,
      borderTopRightRadius: Radius.sheet,
      borderTopWidth: StyleSheet.hairlineWidth,
      borderColor: theme.border,
      overflow: "hidden",
    },
    modalToolbar: {
      alignSelf: "stretch",
      minHeight: 60,
    },
    handle: {
      alignSelf: "center",
      width: 48,
      height: 5,
      borderRadius: Radius.full,
      backgroundColor: theme.textTertiary,
      marginTop: Space.sm,
      marginBottom: Space.xs,
    },
    closeBtn: {
      alignSelf: "flex-start",
      marginLeft: Space.sm,
    },
    modalPlot: {
      flex: 1,
      minHeight: MODAL_PLOT_MIN,
      marginHorizontal: Space.sm,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: theme.border,
      borderRadius: Radius.md,
      backgroundColor: theme.surface,
      overflow: "hidden",
    },
    skiaLoading: {
      flex: 1,
      alignItems: "center",
      justifyContent: "center",
    },
  });
