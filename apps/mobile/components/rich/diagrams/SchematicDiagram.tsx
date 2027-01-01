/** A single clock walks the server's particle and wavefront samples. */
import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { Circle, Group, Path, Skia } from "@shopify/react-native-skia";
import { useDerivedValue, type SharedValue } from "react-native-reanimated";

import { PlaybackButton } from "@/components/rich/PlaybackButton";
import { DiagramFrame, useDiagramFont, useDiagramTitle, useWorldCanvas } from "@/components/rich/diagrams/DiagramFrame";
import type { SchematicSpec } from "@/components/rich/diagrams/spec";
import { measureDiagramText } from "@/components/rich/diagrams/textWidth";
import { HaloText } from "@/components/rich/skia/HaloText";
import { usePlayback } from "@/components/rich/usePlayback";
import { sampleAt, type Track } from "@/lib/physics/schematic";
import { useTheme } from "@/lib/theme/colors";

function Particle({ track, progress, color }: {
  track: Track;
  progress: SharedValue<number>;
  color: string;
}) {
  const { samples, ring } = track;
  const point = useDerivedValue(() => sampleAt(samples, progress.value));
  const cx = useDerivedValue(() => point.value[0]);
  const cy = useDerivedValue(() => point.value[1]);
  const r = useDerivedValue(() => point.value[2]);
  return <Circle cx={cx} cy={cy} r={r} color={color} style={ring ? "stroke" : "fill"} strokeWidth={1.4} />;
}

export function SchematicDiagram({ spec, content }: { spec: SchematicSpec; content: string }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const font = useDiagramFont();
  const { width, height } = useWorldCanvas(spec.bounds);
  const title = useDiagramTitle(spec);
  const { strokes, captions, tracks } = spec.schematic;
  const animated = tracks.length > 0;
  const { progress, play, pause, isPlaying, placeRef } = usePlayback({
    duration: 3200, animated, autoplay: animated, loop: true, resetKey: content,
  });
  const paths = useMemo(() => strokes.map(({ points }) => {
    const builder = Skia.PathBuilder.Make();
    points.forEach(([x, y], i) => i ? builder.lineTo(x, y) : builder.moveTo(x, y));
    return builder.detach();
  }), [strokes]);
  const colors = { ink: theme.text, muted: theme.textSecondary, primary: theme.primary, secondary: theme.success };
  const scale = Math.min(width / 320, height / 200);
  return (
    <DiagramFrame
      testID="schematic-canvas" markers={["diagram-schematic"]} title={title}
      description={spec.alt ?? captions.map(c => c.text).join(", ")}
      width={width} height={height} placeRef={animated ? placeRef : undefined}
      footer={animated ? (
        <PlaybackButton testID="schematic" isPlaying={isPlaying} onPlay={play} onPause={pause}
          playLabel={t("rich.simulation_play_a11y")} pauseLabel={t("rich.simulation_pause_a11y")} />
      ) : undefined}
    >
      <Group transform={[{ translateX: (width - 320 * scale) / 2 }, { translateY: (height - 200 * scale) / 2 }, { scale }]}>
        {strokes.map((line, i) => (
          <Path key={i} path={paths[i]} color={colors[line.ink]} style="stroke"
            strokeWidth={line.width} strokeCap="round" strokeJoin="round" />
        ))}
        {tracks.map((track, i) => (
          <Particle key={i} track={track} color={colors[track.ink]} progress={progress} />
        ))}
        {font ? captions.map(({ text, x, y, ink }, i) => {
          const w = measureDiagramText(text);
          const left = Math.max(2, Math.min(x - w / 2, 318 - w));
          return <HaloText key={i} text={text} x={left} y={y} font={font} color={colors[ink]} halo={theme.bg} />;
        }) : null}
      </Group>
    </DiagramFrame>
  );
}
