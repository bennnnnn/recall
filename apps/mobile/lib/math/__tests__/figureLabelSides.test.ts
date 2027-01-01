import { figureLayout, parseFigure } from "@/lib/math/geometryFigure";
import { strokesCross } from "@/lib/math/figurePlacement";

const cone = {
  type: "figure",
  shape: "cone",
  points: [
    { name: "O", x: 0, y: 0 },
    { name: "T", x: 0, y: 12 },
    { name: "L", x: -5, y: 0 },
    { name: "R", x: 5, y: 0 },
  ],
  segments: [
    { a: "L", b: "T" },
    { a: "R", b: "T", label: "13 cm" },
    { a: "T", b: "O", label: "h = 12 cm", dashed: true },
    { a: "O", b: "R", label: "5 cm", dashed: true },
  ],
};

test("a cone's height keeps its value inside the cone, off its slant", () => {
  const spec = parseFigure(cone);
  if (!spec) throw new Error("the cone did not parse");
  const { labels, lines } = figureLayout(spec, 300);
  const height = labels.find((label) => label.text.endsWith("12 cm"));
  if (!height) throw new Error("the height has no label");
  const axis = lines[2]!;
  const beside = { x: axis.from.x, y: height.y };
  const slants = [lines[0]!, lines[1]!];
  expect(
    slants.some((line) => strokesCross([beside, height], [line.from, line.to])),
  ).toBe(false);
});

test("two strokes cross only between their ends", () => {
  const across: [{ x: number; y: number }, { x: number; y: number }] = [
    { x: 0, y: 0 },
    { x: 10, y: 0 },
  ];
  expect(
    strokesCross(across, [
      { x: 5, y: -5 },
      { x: 5, y: 5 },
    ]),
  ).toBe(true);
  expect(
    strokesCross(across, [
      { x: 15, y: -5 },
      { x: 15, y: 5 },
    ]),
  ).toBe(false);
});
