/**
 * The field diagram's marks in canvas pixels, before any Skia path: a charge's
 * sign, a wire's dot or cross, and where a label sits under a mark. Pure, so the
 * tests read what is drawn (`FieldDiagram.tsx` only turns these into paths).
 */
import { DIAGRAM_FONT_SIZE, measureDiagramText } from "@/components/rich/diagrams/textWidth";
import type { FieldScene } from "@/lib/physics/field";

export type Ends = { x1: number; y1: number; x2: number; y2: number };
export type Disc = { px: number; py: number; r: number };

const LABEL_GAP = 4;
/** A wire's dot and its cross's arms, as a share of its radius. */
const WIRE_DOT = 0.35;
const WIRE_CROSS = 0.55;

/** A plus or a minus centred on (x, y), `size` from the centre to each end. */
export function signStrokes(x: number, y: number, size: number, sign: 1 | -1): Ends[] {
  const across = { x1: x - size, y1: y, x2: x + size, y2: y };
  return sign > 0 ? [across, { x1: x, y1: y - size, x2: x, y2: y + size }] : [across];
}

/**
 * Each wire end-on: its ring, and in it a dot for a current out of the page or
 * a cross (×, two strokes) for one into it.
 */
export function wireMarks(scene: FieldScene): { rings: Disc[]; dots: Disc[]; crosses: Ends[] } {
  const dots: Disc[] = [];
  const crosses: Ends[] = [];
  for (const wire of scene.wires) {
    const { px, py } = wire.centre;
    if (wire.current > 0) {
      dots.push({ px, py, r: wire.r * WIRE_DOT });
    } else {
      const arm = wire.r * WIRE_CROSS;
      crosses.push({ x1: px - arm, y1: py - arm, x2: px + arm, y2: py + arm });
      crosses.push({ x1: px - arm, y1: py + arm, x2: px + arm, y2: py - arm });
    }
  }
  const rings = scene.wires.map((wire) => ({ px: wire.centre.px, py: wire.centre.py, r: wire.r }));
  return { rings, dots, crosses };
}

/** Where `text` starts and its baseline sits, centred under a mark of radius `r`. */
export function labelUnder(px: number, py: number, r: number, text: string): { x: number; y: number } {
  return { x: px - measureDiagramText(text) / 2, y: py + r + LABEL_GAP + DIAGRAM_FONT_SIZE };
}
