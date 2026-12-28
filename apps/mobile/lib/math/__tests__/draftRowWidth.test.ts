import { draftRowWidth, FRACTION_MIN_WIDTH } from "@/lib/math/keyboard/draftRowWidth";

const width = (row: string, size = 28, fontScale = 1) => draftRowWidth(row, size, fontScale);

it("a fraction is as wide as its wider part at the row's own size, and never under its bar", () => {
  expect(width("\\frac{x}{2}")).toBeGreaterThanOrEqual(FRACTION_MIN_WIDTH);
  expect(width("\\frac{123x+456}{2}")).toBeGreaterThan(width("123x+456"));
  expect(width("\\frac{2}{123x+456}")).toBeCloseTo(width("\\frac{123x+456}{2}"));
  // In a fraction and under a root too.
  expect(width("\\frac{\\frac{123x+456}{2}}{3}")).toBeGreaterThan(width("\\frac{123x+456}{2}"));
  expect(width("\\sqrt{\\frac{123x+456}{2}}")).toBeGreaterThan(width("\\sqrt{123x+456}"));
});

it("four small fractions are wider than a reply would draw them (review of #3284)", () => {
  expect(width("\\frac{x}{2}+\\frac{y}{3}+\\frac{x}{4}+\\frac{y}{5}=10", 19.21)).toBeGreaterThan(250);
});

it("text grows with the phone's text size, a bar does not", () => {
  expect(width("x+y=5", 16, 1.5)).toBeCloseTo(1.5 * width("x+y=5", 16));
  expect(width("\\frac{1}{2}", 8, 1.5)).toBe(width("\\frac{1}{2}", 8));
});
