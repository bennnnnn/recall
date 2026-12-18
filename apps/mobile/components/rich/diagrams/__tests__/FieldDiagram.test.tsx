/**
 * The electric field diagram's render: it draws what the fence names (every
 * line, an arrowhead per arrow, each charge or plate, the neutral point), its
 * title carries the part's letter, the canvas is one image with the fence's
 * alt, and a malformed fence shows the fallback line. Markers are hidden from
 * screen readers, so every marker query passes `HIDDEN`.
 */
import { render } from "@testing-library/react-native";

import { labelUnder, wireMarks } from "@/components/rich/diagrams/fieldMarks";
import { PhysicsDiagram } from "@/components/rich/diagrams/PhysicsDiagram";
import { parsePhysicsDiagram } from "@/components/rich/diagrams/spec";
import { measureDiagramText } from "@/components/rich/diagrams/textWidth";
import { layoutFieldScene, type FieldScene } from "@/lib/physics/field";
import { worldViewportHeight } from "@/lib/physics/optics";

import fixture from "../../../../../../docs/fixtures/field_scenes.json";

const HIDDEN = { includeHiddenElements: true };
// The phone's widest field picture's canvas: the most px a unit gets is the least room a
// label has (`useWorldCanvas`); the label's descent and halo, and half a line's width.
const WIDTH = 360;
const DESCENT = 3;
const HALO = 1.5;
const STROKE = 0.75;
const OPEN = "```simulation\n";
const body = (fence: string) => fence.slice(OPEN.length, fence.lastIndexOf("\n```"));

/** The fixture's scene laid out on the canvas, as the diagram draws it. */
function laid(question: string): FieldScene {
  const { raw } = scene(question);
  const spec = parsePhysicsDiagram(raw, "field");
  if (spec?.kind !== "field") throw new Error(`no field spec for ${question}`);
  const height = worldViewportHeight(spec.bounds, WIDTH);
  return layoutFieldScene(spec.field, spec.bounds, WIDTH, height);
}

function scene(question: string): { raw: string; spec: Record<string, any> } {
  const found = fixture.scenes.find((item) => item.question === question);
  if (!found) throw new Error(`no scene for ${question}`);
  const raw = body(found.fence);
  return { raw, spec: JSON.parse(raw) };
}

describe("FieldDiagram", () => {
  it("draws every line, its arrow and both charges of a dipole", async () => {
    const { raw, spec } = scene("a positive and a negative charge");
    const { getByTestId, getAllByTestId, queryByTestId, getByText } = await render(
      <PhysicsDiagram content={raw} kind="field" />,
    );
    expect(getByTestId("field-canvas")).toBeTruthy();
    expect(getAllByTestId("field-line", HIDDEN)).toHaveLength(spec.field.lines.length);
    expect(getAllByTestId("field-arrow", HIDDEN)).toHaveLength(spec.field.arrows.length);
    expect(getByTestId("field-charge-positive", HIDDEN)).toBeTruthy();
    expect(getByTestId("field-charge-negative", HIDDEN)).toBeTruthy();
    expect(queryByTestId("field-neutral", HIDDEN)).toBeNull();
    // The part's letter before the title (no translation loads in tests: the English one).
    expect(getByText("(a) Electric Field")).toBeTruthy();
  });

  it("marks the neutral point between two like charges", async () => {
    const { raw } = scene("two negative charges");
    const { getAllByTestId, getByTestId } = await render(<PhysicsDiagram content={raw} kind="field" />);
    expect(getAllByTestId("field-charge-negative", HIDDEN)).toHaveLength(2);
    expect(getByTestId("field-neutral", HIDDEN)).toBeTruthy();
  });

  it("draws both plates and gives the canvas the fence's alt as one image", async () => {
    const { raw, spec } = scene("between two oppositely charged flat metal plates");
    const { getByTestId, getByLabelText } = await render(<PhysicsDiagram content={raw} kind="field" />);
    expect(getByTestId("field-plate-positive", HIDDEN)).toBeTruthy();
    expect(getByTestId("field-plate-negative", HIDDEN)).toBeTruthy();
    expect(getByLabelText(spec.alt).props.accessibilityRole).toBe("image");
  });

  it("draws a wire end-on with its current's mark and its label", async () => {
    const out = scene("a wire carrying a current out of the page");
    const { getByTestId, getAllByTestId, getByText } = await render(
      <PhysicsDiagram content={out.raw} kind="field" />,
    );
    expect(getByTestId("field-wire-out", HIDDEN)).toBeTruthy();
    expect(getAllByTestId("field-line", HIDDEN)).toHaveLength(out.spec.field.lines.length);
    expect(getByText("Magnetic Field")).toBeTruthy();
    const into = scene("a wire carrying a current into the page");
    const drawn = await render(<PhysicsDiagram content={into.raw} kind="field" />);
    expect(drawn.getByTestId("field-wire-in", HIDDEN)).toBeTruthy();
  });

  it("marks a current out of the page with a dot and one into it with a cross", () => {
    const out = wireMarks(laid("a wire carrying a current out of the page"));
    expect(out.rings).toHaveLength(1);
    expect(out.dots).toHaveLength(1);
    expect(out.crosses).toHaveLength(0);
    expect(out.dots[0].r).toBeLessThan(out.rings[0].r);
    const into = wireMarks(laid("a wire carrying a current into the page"));
    expect(into.dots).toHaveLength(0);
    expect(into.crosses).toHaveLength(2);
    // The cross's two strokes meet at the wire's centre, inside its ring.
    const [ring] = into.rings;
    for (const stroke of into.crosses) {
      expect((stroke.x1 + stroke.x2) / 2).toBeCloseTo(ring.px, 6);
      expect((stroke.y1 + stroke.y2) / 2).toBeCloseTo(ring.py, 6);
      expect(Math.hypot(stroke.x1 - ring.px, stroke.y1 - ring.py)).toBeLessThan(ring.r);
    }
  });

  it("sets each wire's label under it, clear of the first field circle", () => {
    for (const [question, label] of [
      ["a wire carrying a current out of the page", "I = 20 A"],
      ["a wire carrying a current into the page", "I = 5 A"],
      ["a wire carrying a small current", "I = 0.00125 A"],
    ] as const) {
      const drawn = laid(question);
      const [wire] = drawn.wires;
      expect(wire.label).toBe(label);
      const at = labelUnder(wire.centre.px, wire.centre.py, wire.r, label);
      expect(at.x + measureDiagramText(label) / 2).toBeCloseTo(wire.centre.px, 6);
      expect(at.y).toBeGreaterThan(wire.centre.py + wire.r);
      // The label's far corners (descent and halo) inside the first circle, with its stroke.
      const [first] = drawn.lines;
      const circle = Math.hypot(first[0].px - wire.centre.px, first[0].py - wire.centre.py);
      const halfWidth = measureDiagramText(label) / 2 + HALO;
      const corner = Math.hypot(halfWidth, at.y + DESCENT + HALO - wire.centre.py);
      expect(corner).toBeLessThan(circle - STROKE);
    }
  });

  it("shows the fallback line for a fence it cannot read", async () => {
    const { spec } = scene("a positive charge");
    const broken = JSON.stringify({ ...spec, field: { ...spec.field, lines: [] } });
    const { getByTestId } = await render(<PhysicsDiagram content={broken} kind="field" />);
    expect(getByTestId("physics-diagram-fallback")).toBeTruthy();
  });
});
