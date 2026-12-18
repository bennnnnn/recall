/**
 * A field diagram: the field lines exactly as the server traced them, one
 * arrowhead on each, the charges or plates they run between (or the wire,
 * end-on, they circle: a dot for a current out of the page, a cross for one
 * into it), and the neutral points. The phone works out no field
 * (`lib/physics/field.ts`).
 */
import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { Group, Path, Skia, type SkFont, type SkPath } from "@shopify/react-native-skia";

import { appendArrowHead, pointsPath, segmentsPath } from "@/components/rich/skia/paths";
import { HaloText } from "@/components/rich/skia/HaloText";
import {
  DiagramFrame,
  useDiagramFont,
  useDiagramTitle,
  useWorldCanvas,
} from "@/components/rich/diagrams/DiagramFrame";
import { labelUnder, signStrokes, wireMarks, type Disc } from "@/components/rich/diagrams/fieldMarks";
import type { FieldDiagramSpec } from "@/components/rich/diagrams/spec";
import { fieldTitle, layoutFieldScene, type FieldScene } from "@/lib/physics/field";
import { useTheme, type Theme } from "@/lib/theme/colors";

const LINE_STROKE = 1.5;
const HEAD = 7;
const PLATE_STROKE = 5;
const SIGN_STROKE = 2;
/** The + or − inside a charge, as a share of its radius. */
const SIGN_SIZE = 0.5;
const PLATE_SIGN = 4;
const PLATE_SIGN_OFFSET = 10;
const NEUTRAL_MARK = 5;

function scenePaths(scene: FieldScene) {
  const heads = Skia.PathBuilder.Make();
  for (const arrow of scene.arrows) {
    appendArrowHead(heads, arrow.tip.px, arrow.tip.py, arrow.ux, arrow.uy, HEAD, "filled");
  }
  const discs = (sign: 1 | -1): SkPath => {
    const path = Skia.PathBuilder.Make();
    for (const charge of scene.charges) {
      if (charge.sign === sign) path.addCircle(charge.centre.px, charge.centre.py, charge.r);
    }
    return path.detach();
  };
  const signs = scene.charges.flatMap((charge) =>
    signStrokes(charge.centre.px, charge.centre.py, charge.r * SIGN_SIZE, charge.sign),
  );
  // Each plate's signs sit on its outer side, clear of the lines between the plates.
  const plateSigns = scene.plates.flatMap((plate) => {
    const away = outward(scene, plate) * PLATE_SIGN_OFFSET;
    return plate.marks.flatMap((mark) => signStrokes(mark.px, mark.py + away, PLATE_SIGN, plate.sign));
  });
  return {
    lines: scene.lines.map((line) => pointsPath(line)),
    heads: heads.detach(),
    positive: discs(1),
    negative: discs(-1),
    signs: segmentsPath(signs),
    plates: scene.plates.map((plate) => ({
      sign: plate.sign,
      path: segmentsPath([{ x1: plate.from.px, y1: plate.from.py, x2: plate.to.px, y2: plate.to.py }]),
    })),
    plateSigns: segmentsPath(plateSigns),
    neutral: segmentsPath(
      scene.neutral.flatMap((point) => [
        { x1: point.px - NEUTRAL_MARK, y1: point.py - NEUTRAL_MARK, x2: point.px + NEUTRAL_MARK, y2: point.py + NEUTRAL_MARK },
        { x1: point.px - NEUTRAL_MARK, y1: point.py + NEUTRAL_MARK, x2: point.px + NEUTRAL_MARK, y2: point.py - NEUTRAL_MARK },
      ]),
    ),
  };
}

function discsPath(discs: Disc[]): SkPath {
  const path = Skia.PathBuilder.Make();
  for (const disc of discs) path.addCircle(disc.px, disc.py, disc.r);
  return path.detach();
}

/** A wire's mark: a dot for a current out of the page, a cross (×) for one into it. */
function wirePaths(scene: FieldScene) {
  const marks = wireMarks(scene);
  return { rings: discsPath(marks.rings), dots: discsPath(marks.dots), crosses: segmentsPath(marks.crosses) };
}

/** One marker per thing the fence draws, for tests and screen readers. */
function fieldMarkers(field: FieldDiagramSpec["field"]): string[] {
  return [
    ...field.lines.map(() => "field-line"),
    ...field.arrows.map(() => "field-arrow"),
    ...field.charges.map((charge) => (charge.sign > 0 ? "field-charge-positive" : "field-charge-negative")),
    ...field.plates.map((plate) => (plate.sign > 0 ? "field-plate-positive" : "field-plate-negative")),
    ...field.wires.map((wire) => (wire.current > 0 ? "field-wire-out" : "field-wire-in")),
    ...field.neutral.map(() => "field-neutral"),
  ];
}

type LabelsProps = { scene: FieldScene; font: SkFont; theme: Theme; neutralText: string };

/** Each charge's and wire's label under it, and the neutral points' word under each. */
function FieldLabels({ scene, font, theme, neutralText }: LabelsProps) {
  const labelled = [...scene.charges, ...scene.wires].flatMap((mark) =>
    mark.label ? [{ ...labelUnder(mark.centre.px, mark.centre.py, mark.r, mark.label), text: mark.label }] : [],
  );
  return (
    <>
      {labelled.map((label, index) => (
        <HaloText key={`label-${index}`} {...label} font={font} color={theme.text} halo={theme.bg} />
      ))}
      {scene.neutral.map((point, index) => (
        <HaloText
          key={`neutral-label-${index}`}
          {...labelUnder(point.px, point.py, NEUTRAL_MARK, neutralText)}
          text={neutralText}
          font={font}
          color={theme.textSecondary}
          halo={theme.bg}
        />
      ))}
    </>
  );
}

/** Which way is away from the other plate, on screen: -1 up, 1 down. */
function outward(scene: FieldScene, plate: FieldScene["plates"][number]): number {
  const others = scene.plates.filter((other) => other !== plate);
  if (!others.length) return -1;
  return plate.from.py < others[0].from.py ? -1 : 1;
}

export function FieldDiagram({ spec }: { spec: FieldDiagramSpec }) {
  const theme = useTheme();
  const { t } = useTranslation();
  const { width, height } = useWorldCanvas(spec.bounds);
  const font = useDiagramFont();
  const title = fieldTitle(useDiagramTitle(spec), spec.field.part);
  const scene = useMemo(() => layoutFieldScene(spec.field, spec.bounds, width, height), [height, spec, width]);
  const paths = useMemo(() => scenePaths(scene), [scene]);
  const wires = useMemo(() => wirePaths(scene), [scene]);
  const description = spec.alt ?? title;
  const neutralText = t("rich.diagram_mark_neutral");

  const markers = useMemo(() => fieldMarkers(spec.field), [spec]);

  const lineColor = theme.textSecondary;
  const positive = theme.danger;
  const negative = theme.primary;
  return (
    <DiagramFrame
      testID="field-canvas"
      title={title}
      description={description}
      width={width}
      height={height}
      markers={markers}
    >
      <Group clip={Skia.XYWHRect(0, 0, width, height)}>
        {paths.lines.map((line, index) => (
          <Path
            key={`line-${index}`}
            path={line}
            color={lineColor}
            style="stroke"
            strokeWidth={LINE_STROKE}
            strokeJoin="round"
            strokeCap="round"
          />
        ))}
        <Path path={paths.heads} color={lineColor} style="fill" />
        {paths.plates.map((plate, index) => (
          <Path
            key={`plate-${index}`}
            path={plate.path}
            color={plate.sign > 0 ? positive : negative}
            style="stroke"
            strokeWidth={PLATE_STROKE}
            strokeCap="round"
          />
        ))}
        <Path path={paths.plateSigns} color={theme.text} style="stroke" strokeWidth={1.5} strokeCap="round" />
        <Path path={paths.positive} color={positive} style="fill" />
        <Path path={paths.negative} color={negative} style="fill" />
        <Path path={paths.signs} color={theme.bg} style="stroke" strokeWidth={SIGN_STROKE} strokeCap="round" />
        <Path path={paths.neutral} color={theme.text} style="stroke" strokeWidth={1.5} strokeCap="round" />
        <Path path={wires.rings} color={theme.bg} style="fill" />
        <Path path={wires.rings} color={theme.text} style="stroke" strokeWidth={SIGN_STROKE} />
        <Path path={wires.dots} color={theme.text} style="fill" />
        <Path path={wires.crosses} color={theme.text} style="stroke" strokeWidth={SIGN_STROKE} strokeCap="round" />
      </Group>
      {font ? <FieldLabels scene={scene} font={font} theme={theme} neutralText={neutralText} /> : null}
    </DiagramFrame>
  );
}
