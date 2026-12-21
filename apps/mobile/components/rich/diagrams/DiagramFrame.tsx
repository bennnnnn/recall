/**
 * What every physics diagram shares around its canvas: the title above it in
 * the figure style, the canvas as one image for a screen reader, the label
 * font, and the fallback line a malformed fence shows instead.
 */
import { useMemo, type ReactNode, type RefObject } from "react";
import { StyleSheet, Text, View, type HostInstance } from "react-native";
import { useTranslation } from "react-i18next";
import { Canvas, type SkFont } from "@shopify/react-native-skia";

import { figureTitleStyle, figureWidth } from "@/components/rich/figure";
import { useSkiaFont } from "@/components/rich/skia/skiaFont";
import { DIAGRAM_FONT_SIZE } from "@/components/rich/diagrams/textWidth";
import type { PhysicsDiagramSpec } from "@/components/rich/diagrams/spec";
import { worldViewportHeight, type WorldBounds } from "@/lib/physics/optics";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { useReadingWidth } from "@/hooks/useReadingWidth";

/**
 * The invisible markers exist for component tests, which cannot see inside a
 * Skia canvas. They are never shipped to a screen reader.
 */
const RENDER_TEST_MARKERS = process.env.NODE_ENV === "test";

/**
 * Source Sans 3, the diagrams' face (the UI draws in the system face, which Skia
 * cannot measure ahead): unlike SpaceMono it carries Ω, λ and θ, and a Skia font
 * has no fallback for a glyph it lacks. `textWidth.ts` holds its advances, so the
 * layout knows every label's width before it loads. Read once a session (`skiaFont.ts`):
 * a diagram drawn while it loads gets its labels when it lands.
 */
export function useDiagramFont(): SkFont | null {
  return useSkiaFont(
    require("@expo-google-fonts/source-sans-3/400Regular/SourceSans3_400Regular.ttf"),
    DIAGRAM_FONT_SIZE,
  );
}

/**
 * The canvas of a diagram drawn in world units (rays, waves, field lines): the figure's width
 * on this screen, and the height its bounds take at that width.
 */
export function useWorldCanvas(bounds: WorldBounds): { width: number; height: number } {
  const screenWidth = useReadingWidth();
  const width = figureWidth(screenWidth);
  const height = useMemo(() => worldViewportHeight(bounds, width), [bounds, width]);
  return { width, height };
}

/** The translated scene title when the fence names one, else its English title. */
export function useDiagramTitle(spec: PhysicsDiagramSpec): string {
  const { t } = useTranslation();
  const fallback = spec.title ?? t(`rich.diagram_title_${spec.kind}`);
  return spec.titleKey
    ? t(`rich.scene_title_${spec.titleKey}`, { defaultValue: fallback })
    : fallback;
}

type FrameProps = {
  testID: string;
  title: string;
  /** The fence's `alt`, or a description built from the diagram. */
  description: string;
  width: number;
  height: number;
  children: ReactNode;
  footer?: ReactNode;
  /** A moving figure's place on screen (`usePlayback`). */
  placeRef?: RefObject<HostInstance | null>;
};

/**
 * A figure's title, its canvas (one image to a screen reader) and what sits under it: the
 * frame of every diagram and physics scene. `testMarkers` is drawn over the canvas only
 * in render tests (`RENDER_TEST_MARKERS`).
 */
export function FigureFrame({
  testID, title, description, width, height, children, footer, placeRef, testMarkers,
}: FrameProps & { testMarkers: ReactNode }) {
  const theme = useTheme();
  const styles = useMemo(() => makeFigureFrameStyles(theme), [theme]);
  return (
    <View ref={placeRef} collapsable={false} style={styles.wrap}>
      <Text style={styles.title}>{title}</Text>
      <View
        accessible
        accessibilityRole="image"
        accessibilityLabel={description}
        style={{ width, height }}
      >
        <Canvas testID={testID} style={{ width, height }}>
          {children}
        </Canvas>
        {RENDER_TEST_MARKERS ? testMarkers : null}
      </View>
      {footer}
    </View>
  );
}

export function DiagramFrame({
  markers,
  ...frame
}: FrameProps & {
  /** Test-only ids for what the canvas drew; see `RENDER_TEST_MARKERS`. */
  markers: string[];
}) {
  // The face the diagram draws its labels in: once it is in, they are (`diagram-labels`).
  const labelled = useDiagramFont() !== null;
  return (
    <FigureFrame
      {...frame}
      testMarkers={
        <View
          pointerEvents="none"
          accessibilityElementsHidden
          importantForAccessibility="no-hide-descendants"
          style={StyleSheet.absoluteFill}
        >
          {markers.map((id, index) => (
            <View key={`${id}-${index}`} testID={id} style={markerStyle} />
          ))}
          {labelled ? <View testID="diagram-labels" style={markerStyle} /> : null}
        </View>
      }
    />
  );
}

export function DiagramFallback() {
  const theme = useTheme();
  const { t } = useTranslation();
  const styles = useMemo(() => makeFigureFrameStyles(theme), [theme]);
  return (
    <View testID="physics-diagram-fallback" style={styles.fallback}>
      <Text style={styles.fallbackText}>{t("rich.simulation_error")}</Text>
    </View>
  );
}

const markerStyle = {
  position: "absolute" as const,
  width: 1,
  height: 1,
  opacity: 0,
};

/** The frame's styles; a simulation scene draws in the same frame. */
export function makeFigureFrameStyles(theme: Theme) {
  return StyleSheet.create({
    wrap: {
      marginVertical: Space.xs,
      alignItems: "center",
    },
    title: figureTitleStyle(theme),
    fallback: {
      marginVertical: Space.xs,
      padding: Space.sm,
      borderRadius: Radius.md,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: theme.border,
    },
    fallbackText: {
      ...Type.compact,
      color: theme.textSecondary,
    },
  });
}
