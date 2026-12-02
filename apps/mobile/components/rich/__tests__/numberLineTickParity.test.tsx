import { render } from "@testing-library/react-native";

import { NumberLineChart } from "@/components/rich/NumberLineChart";
import { SkiaNumberLineChart } from "@/components/rich/skia/SkiaNumberLineChart";
import { formatTick } from "@/lib/math/numberLineMarks";
import { type GraphSpec } from "@/lib/math/graphSpec";

const mockFont = {
  measureText: (text: string) => ({ x: 0, y: 0, width: text.length * 6.6, height: 11 }),
};

// SVG draws here: the Skia check below renders the Skia chart on its own.
jest.mock("@/lib/skiaAvailability", () => ({ isSkiaAvailable: () => false }));
jest.mock("@/components/rich/skia/skiaFont", () => ({ useSkiaFont: () => mockFont }));
// Skia's Text, drawn as text so the test can read what it writes.
jest.mock("@shopify/react-native-skia", () => {
  const actual = jest.requireActual("@shopify/react-native-skia");
  const { createElement } = jest.requireActual("react");
  const { Text: NativeText } = jest.requireActual("react-native");
  return { ...actual, Text: ({ text }: { text: string }) => createElement(NativeText, null, text) };
});
// The real formatter, watched: both renderers must write their ticks through it.
jest.mock("@/lib/math/numberLineMarks", () => {
  const actual = jest.requireActual("@/lib/math/numberLineMarks");
  return { ...actual, formatTick: jest.fn(actual.formatTick) };
});

const PROPS = {
  width: 320,
  height: 80,
  color: "#000",
  axisColor: "#111",
  labelColor: "#222",
  surfaceColor: "#fff",
};

const SPECS: GraphSpec[] = [
  {
    type: "number_line",
    expr: "-7 < x <= 2.25",
    intervals: [{ start: -7, end: 2.25, start_inclusive: false, end_inclusive: true }],
  } as GraphSpec,
  {
    type: "number_line",
    expr: "x > 3",
    intervals: [{ start: 3, end: null, start_inclusive: false, end_inclusive: false }],
  } as GraphSpec,
  {
    type: "number_line",
    expr: "x <= -40",
    intervals: [{ start: null, end: -40, start_inclusive: false, end_inclusive: true }],
  } as GraphSpec,
];

describe("a number line's tick labels", () => {
  it.each(SPECS.map((spec) => [spec.expr, spec] as const))(
    "are the same on the SVG and the Skia chart: %s",
    async (_expr, spec) => {
      jest.mocked(formatTick).mockClear();
      const svg = await render(<NumberLineChart spec={spec} {...PROPS} />);
      const svgCalls = jest.mocked(formatTick).mock.results.map((result) => result.value as string);
      jest.mocked(formatTick).mockClear();
      const skia = await render(<SkiaNumberLineChart spec={spec} {...PROPS} />);
      const skiaCalls = jest.mocked(formatTick).mock.results.map((result) => result.value as string);

      expect(svgCalls.length).toBeGreaterThan(0);
      expect(skiaCalls).toEqual(svgCalls);
      const svgText = JSON.stringify(svg.toJSON());
      const skiaText = JSON.stringify(skia.toJSON());
      for (const label of svgCalls) {
        expect(svgText).toContain(`"${label}"`);
        expect(skiaText).toContain(`"${label}"`);
      }
    },
  );
});
