/** What `SimulationBlock` draws from: the scene read from its fence, laid out, and its clock. */
import { useCallback, useMemo } from "react";
import { useTranslation } from "react-i18next";

import {
  inclineDirections,
  inclineSurface,
  inclineWedge,
  layoutSimulationScene,
  parseSimulationSpec,
  sceneTitle,
  SIMULATION_HEIGHT,
  SIMULATION_MIN_HEIGHT,
  SIMULATION_PAD,
  sceneStages,
  simulationAccessibilityLabel,
  stagedDuration,
  simulationIsAnimated,
  simulationTransform,
  simulationViewportHeight,
  worldToScreen,
  type SceneLayout,
  type SimulationSpec,
} from "@/lib/physics/simulation";
import { DIAGRAM_KINDS } from "@/lib/physics/diagramKind";
import { SCENE_KINDS } from "@/lib/physics/simulation/parse";
import { isClosedPath } from "@/lib/physics/simulation/paths";
import { supportGeometry } from "@/lib/physics/simulation/parts";
import { Motion } from "@/lib/theme/motion";
import { useTheme } from "@/lib/theme/colors";
import { figureWidth } from "@/components/rich/figure";
import { useFigureFont } from "@/components/rich/skia/figureFont";
import { useSkiaFont } from "@/components/rich/skia/skiaFont";
import { usePlayback } from "@/components/rich/usePlayback";
import { measureRuns } from "@/components/rich/skia/fontRuns";
import { pointsPath } from "@/components/rich/skia/paths";
import { LABEL_FONT_SIZE } from "@/components/rich/simulation/labels";
import { useFenceRefused } from "@/components/rich/useFenceRefused";
import { useReadingWidth } from "@/hooks/useReadingWidth";

/** The math faces set a size larger, so a fallback glyph stands as tall as the labels beside it. */
const FALLBACK_FONT_SIZE = 13;

/** A circuit, rays and a wave reach `PhysicsDiagram`; any other type is no kind this build draws. */
const SCENE_BODY = { json: true, kinds: { field: "type", known: [...SCENE_KINDS, ...DIAGRAM_KINDS] } };

const PERIODIC: readonly SimulationSpec["type"][] = ["orbit", "spring", "pendulum"];

/** Periodic motion goes round again while playing; the rest hold their end. An orbit that
 * does not close (a wheel speeding up for 4 s) holds its end too. */
export function sceneLoops(spec: SimulationSpec, layout: Pick<SceneLayout, "tracks">): boolean {
  return PERIODIC.includes(spec.type) && (spec.type !== "orbit" || layout.tracks.some(isClosedPath));
}

export function useSimulationScene(content: string) {
  const theme = useTheme();
  const { t } = useTranslation();
  const screenWidth = useReadingWidth();
  const font = useFigureFont(LABEL_FONT_SIZE);
  // A symbol the system face has no glyph for comes from the math faces instead,
  // upright first, then italic.
  const upright = useSkiaFont(require("@/assets/fonts/KaTeX_Main-Regular.ttf"), FALLBACK_FONT_SIZE);
  const italic = useSkiaFont(require("@/assets/fonts/KaTeX_Math-Italic.ttf"), FALLBACK_FONT_SIZE);
  const fallbacks = useMemo(() => [upright, italic], [italic, upright]);
  const spec = useMemo(() => parseSimulationSpec(content), [content]);
  useFenceRefused("simulation", content, spec === null, SCENE_BODY);
  const width = figureWidth(screenWidth);
  const height = useMemo(
    () =>
      spec
        ? simulationViewportHeight(
            spec,
            width,
            SIMULATION_PAD,
            SIMULATION_MIN_HEIGHT,
            SIMULATION_HEIGHT,
          )
        : SIMULATION_HEIGHT,
    [spec, width],
  );
  const transform = useMemo(
    () => (spec ? simulationTransform(spec, width, height, SIMULATION_PAD) : null),
    [height, spec, width],
  );
  // A still scene whose arrows the server numbered builds itself on the same clock.
  const stages = useMemo(() => (spec ? sceneStages(spec) : null), [spec]);
  const animated = useMemo(
    () => (spec ? simulationIsAnimated(spec) || stages !== null : false),
    [spec, stages],
  );
  const measure = useCallback(
    (text: string) => measureRuns(text, [font, ...fallbacks]),
    [fallbacks, font],
  );
  const layout = useMemo(
    () =>
      spec && transform
        ? layoutSimulationScene(spec, transform, width, height, measure, LABEL_FONT_SIZE)
        : null,
    [height, measure, spec, transform, width],
  );
  // A spring's coil already runs along its path, so a trail would only
  // stripe the coil.
  const trackPaths = useMemo(
    () => (spec?.type === "spring" || !layout ? [] : layout.tracks.map(pointsPath)),
    [layout, spec],
  );
  const description = useMemo(() => (spec ? simulationAccessibilityLabel(spec, t) : ""), [spec, t]);
  const title = useMemo(() => (spec ? sceneTitle(spec, t) : ""), [spec, t]);
  const playback = usePlayback({
    duration: stages ? stagedDuration(stages.count) : Motion.duration.simulation,
    animated,
    autoplay: true,
    loop: stages === null && spec !== null && layout !== null && sceneLoops(spec, layout),
    resetKey: content,
    // Under Reduce Motion, a built scene is the finished diagram.
    restAtEnd: stages !== null,
  });
  return {
    stages,
    theme,
    t,
    font,
    fallbacks,
    spec,
    width,
    height,
    transform,
    animated,
    layout,
    trackPaths,
    description,
    title,
    ...playback,
  };
}

/** Where the scene's fixed parts sit on screen: what its lines run along and its arrows aim at. */
export function sceneAnchors(
  spec: SimulationSpec,
  transform: ReturnType<typeof simulationTransform>,
  layout: SceneLayout,
) {
  const centre = spec.centre ? worldToScreen(spec.centre.x, spec.centre.y, transform) : null;
  const groundY = worldToScreen(0, 0, transform).py;
  const surface = inclineSurface(spec, transform);
  const wedge = inclineWedge(spec, transform);
  const slope = spec.inclineDeg !== undefined ? inclineDirections(spec.inclineDeg) : null;
  const beam = spec.beam
    ? {
        a: worldToScreen(spec.beam.x1, spec.beam.y1, transform),
        b: worldToScreen(spec.beam.x2, spec.beam.y2, transform),
      }
    : null;
  const pivot = spec.pivot ? worldToScreen(spec.pivot.x, spec.pivot.y, transform) : null;
  const anchor =
    spec.type === "spring" && spec.anchor
      ? worldToScreen(spec.anchor.x, spec.anchor.y, transform)
      : null;
  // A mass hanging below its spring's support, every point of its path under the anchor,
  // hangs from a hatched ceiling as a pendulum does (``supportGeometry``).
  const support = spec.type === "spring" ? spec.anchor : undefined;
  const first = spec.bodies[0]?.path[0];
  const hangs =
    support !== undefined && (spec.bodies[0]?.path.every(([, y]) => y < support.y) ?? false);
  const ceiling =
    anchor && first && hangs
      ? supportGeometry(anchor, worldToScreen(first[0], first[1], transform))
      : null;
  const wheel = layout.pulley
    ? { cx: layout.pulley.centre.px, cy: layout.pulley.centre.py, radius: layout.pulley.radius }
    : null;
  return { centre, groundY, surface, wedge, slope, beam, pivot, anchor, ceiling, wheel };
}

