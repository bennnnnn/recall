/** A circuit schematic: the source on the left, the network along the top. */
import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { Circle, DashPathEffect, Group, Path, Skia, type SkFont } from "@shopify/react-native-skia";

import { useDerivedValue, type SharedValue } from "react-native-reanimated";

import { PlaybackButton } from "@/components/rich/PlaybackButton";
import { usePlayback } from "@/components/rich/usePlayback";
import { figureWidth } from "@/components/rich/figure";
import { HaloText } from "@/components/rich/skia/HaloText";
import { arrowPath, linePath } from "@/components/rich/skia/paths";
import { partSymbolPaths, sourceSymbolPaths } from "@/components/rich/diagrams/circuitSymbols";
import {
  DiagramFrame,
  useDiagramFont,
  useDiagramTitle,
} from "@/components/rich/diagrams/DiagramFrame";
import { physicsDiagramIsAnimated, type CircuitDiagramSpec } from "@/components/rich/diagrams/spec";
import { measureDiagramText } from "@/components/rich/diagrams/textWidth";
import {
  BRACKET_TICK,
  describeCircuit,
  layoutCircuit,
  type CircuitLayout,
  type CircuitRole,
  type TextMark,
  type WireSegment,
} from "@/lib/physics/circuit";
import { useTheme, type Theme } from "@/lib/theme/colors";
import { useReadingWidth } from "@/hooks/useReadingWidth";

const WIRE_STROKE = 1.5;
const PLATE_STROKE = 3;
const JUNCTION_RADIUS = 2.5;
const CURRENT_HEAD = 6;

function ink(role: CircuitRole, theme: Theme, fallback: string): string {
  return role === "result" ? theme.primary : fallback;
}

/**
 * A label where the layout put it. The layout measured it with the face's own
 * advances (`textWidth.ts`), which is what Skia draws, so no re-measure.
 */
function Label({ mark, font, color, theme }: { mark: TextMark; font: SkFont; color: string; theme: Theme }) {
  return <HaloText x={mark.x} y={mark.y} text={mark.text} font={font} color={color} halo={theme.bg} />;
}

function circuitPaths(layout: CircuitLayout) {
  const wires = Skia.PathBuilder.Make();
  for (const segment of layout.wires) {
    wires.moveTo(segment.x1, segment.y1);
    wires.lineTo(segment.x2, segment.y2);
  }
  const brackets = layout.groups.map((group) => {
    const path = Skia.PathBuilder.Make();
    path.moveTo(group.x1, group.y + BRACKET_TICK);
    path.lineTo(group.x1, group.y);
    path.lineTo(group.x2, group.y);
    path.lineTo(group.x2, group.y + BRACKET_TICK);
    return path.detach();
  });
  const current = layout.current
    ? arrowPath(
        layout.current.x,
        layout.current.tailY,
        0,
        -1,
        layout.current.tailY - layout.current.tipY,
        CURRENT_HEAD,
        "filled",
      )
    : null;
  return {
    wires: wires.detach(),
    brackets,
    current,
    source: sourceSymbolPaths(layout.source.kind, layout.source.cx, layout.source.cy),
    parts: layout.parts.map((part) => partSymbolPaths(part.part, part.cx, part.cy)),
  };
}

const PULSE = [3, 17];
const PULSE_PERIOD = PULSE[0] + PULSE[1];
/** Whole periods in one loop, so going back to its start has no jump. */
const PULSES_A_LOOP = 8;

/** The current along one wire, direction only. A wire is its own path, so its pulses start
 * where the wire before it left off and go round a corner without a jump. */
function CurrentPulses({ segment, progress, color }: { segment: WireSegment; progress: SharedValue<number>; color: string }) {
  const { x1, y1, x2, y2, from } = segment;
  const phase = useDerivedValue(() => from - progress.value * PULSE_PERIOD * PULSES_A_LOOP);
  const path = useMemo(() => linePath(x1, y1, x2, y2), [x1, y1, x2, y2]);
  return (
    <Path path={path} color={color} style="stroke" strokeWidth={3.5} strokeCap="round">
      <DashPathEffect intervals={PULSE} phase={phase} />
    </Path>
  );
}

function CircuitSymbols({
  layout,
  drawing,
  theme,
}: {
  layout: CircuitLayout;
  drawing: ReturnType<typeof circuitPaths>;
  theme: Theme;
}) {
  const wireColor = theme.textSecondary;
  return (
    <>
      <Path
        path={drawing.source.stroke}
        color={wireColor}
        style="stroke"
        strokeWidth={WIRE_STROKE}
        strokeCap="round"
        strokeJoin="round"
      />
      {drawing.source.heavy ? (
        <Path path={drawing.source.heavy} color={wireColor} style="stroke" strokeWidth={PLATE_STROKE} />
      ) : null}
      {drawing.parts.map((paths, index) => {
        const color = ink(layout.parts[index].role, theme, wireColor);
        return (
          <Group key={`part-${index}`}>
            <Path
              path={paths.stroke}
              color={color}
              style="stroke"
              strokeWidth={WIRE_STROKE}
              strokeCap="round"
              strokeJoin="round"
            />
            {paths.heavy ? (
              <Path path={paths.heavy} color={color} style="stroke" strokeWidth={2} strokeCap="round" />
            ) : null}
          </Group>
        );
      })}
      {drawing.brackets.map((path, index) => (
        <Path
          key={`bracket-${index}`}
          path={path}
          color={ink(layout.groups[index].role, theme, theme.textTertiary)}
          style="stroke"
          strokeWidth={1}
          strokeJoin="round"
        />
      ))}
      {drawing.current ? (
        <>
          <Path path={drawing.current} color={wireColor} style="stroke" strokeWidth={WIRE_STROKE} strokeJoin="round" />
          <Path path={drawing.current} color={wireColor} style="fill" />
        </>
      ) : null}
    </>
  );
}

function CircuitLabels({ layout, font, theme }: { layout: CircuitLayout; font: SkFont; theme: Theme }) {
  return (
    <>
      {layout.parts.map((part, index) => (
        <Group key={`part-labels-${index}`}>
          {part.label ? (
            <Label mark={part.label} font={font} color={ink(part.role, theme, theme.text)} theme={theme} />
          ) : null}
          {part.detail ? (
            <Label
              mark={part.detail}
              font={font}
              color={ink(part.role, theme, theme.textSecondary)}
              theme={theme}
            />
          ) : null}
        </Group>
      ))}
      {layout.groups.map((group, index) => (
        <Label
          key={`group-label-${index}`}
          mark={group.text}
          font={font}
          color={ink(group.role, theme, theme.textSecondary)}
          theme={theme}
        />
      ))}
      {layout.source.label ? (
        <Label mark={layout.source.label} font={font} color={theme.text} theme={theme} />
      ) : null}
      {layout.current ? (
        <Label mark={layout.current.label} font={font} color={theme.text} theme={theme} />
      ) : null}
    </>
  );
}

export function CircuitDiagram({ spec, content }: { spec: CircuitDiagramSpec; content: string }) {
  const theme = useTheme();
  const { t } = useTranslation();
  const screenWidth = useReadingWidth();
  const width = figureWidth(screenWidth);
  const font = useDiagramFont();
  const title = useDiagramTitle(spec);
  const layout = useMemo(() => layoutCircuit(spec.circuit, width, measureDiagramText), [spec, width]);
  // The title is its own text above the canvas, so the description does not repeat it.
  const description = useMemo(() => spec.alt ?? describeCircuit(spec.circuit, t), [spec, t]);

  const moving = physicsDiagramIsAnimated(spec);
  const { progress, isPlaying, play, pause, placeRef } = usePlayback({
    duration: 4000,
    animated: moving,
    autoplay: moving,
    loop: true,
    resetKey: content,
  });
  const drawing = useMemo(() => circuitPaths(layout), [layout]);
  const markers = useMemo(
    () => [
      `diagram-source-${spec.circuit.source.kind}`,
      ...layout.parts.map((part) => `diagram-part-${part.part}`),
      ...layout.parts.filter((part) => part.role === "result").map(() => "diagram-part-result"),
      ...layout.groups.map((group) => (group.role === "result" ? "diagram-group-result" : "diagram-group")),
      ...layout.junctions.map(() => "diagram-junction"),
      ...(layout.current ? ["diagram-current"] : []),
    ],
    [layout, spec],
  );

  const wireColor = theme.textSecondary;
  return (
    <DiagramFrame
      placeRef={placeRef}
      testID="circuit-canvas"
      footer={moving ? (
        <PlaybackButton
          testID="circuit"
          isPlaying={isPlaying}
          onPlay={play}
          onPause={pause}
          playLabel={t("rich.simulation_play_a11y")}
          pauseLabel={t("rich.simulation_pause_a11y")}
        />
      ) : null}
      title={title}
      description={description}
      width={width}
      height={layout.height}
      markers={markers}
    >
      <Group transform={[{ translateX: layout.offsetX }, { scale: layout.scale }]}>
        <Path
          path={drawing.wires}
          color={wireColor}
          style="stroke"
          strokeWidth={WIRE_STROKE}
          strokeCap="round"
          strokeJoin="round"
        />
        {moving ? (
          layout.wires.map((segment, index) => (
            <CurrentPulses key={`pulses-${index}`} segment={segment} progress={progress} color={theme.primary} />
          ))
        ) : null}
        {layout.junctions.map((junction, index) => (
          <Circle key={`junction-${index}`} cx={junction.x} cy={junction.y} r={JUNCTION_RADIUS} color={wireColor} />
        ))}
        <CircuitSymbols layout={layout} drawing={drawing} theme={theme} />
        {/* Labels last, each with a halo, so no wire strikes one through. */}
        {font ? <CircuitLabels layout={layout} font={font} theme={theme} /> : null}
      </Group>
    </DiagramFrame>
  );
}
