import { orbHex, orbColors } from "@/features/speech/model/orbColors";
import { ACCENTS } from "@/lib/theme/accent";

/** How bright a colour looks: 0.2126 R + 0.7152 G + 0.0722 B, in linear light. */
function luminance([r, g, b]: [number, number, number]): number {
  const linear = (c: number) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
}

const cases = Object.entries(ACCENTS).flatMap(([name, { light, dark }]) => [
  [`${name}, light`, { primary: light.primary, isDark: false }] as const,
  [`${name}, dark`, { primary: dark.primary, isDark: true }] as const,
]);

it.each(cases)("%s: colours a screen can show, each lighter than the last, none glaring", (_name, theme) => {
  const { deep, main, light, pale } = orbColors(theme);
  for (const channel of [deep, main, light, pale].flat()) {
    expect(channel).toBeGreaterThanOrEqual(0);
    expect(channel).toBeLessThanOrEqual(1);
  }
  expect(luminance(deep)).toBeLessThan(luminance(main));
  expect(luminance(main)).toBeLessThan(luminance(light));
  expect(luminance(main)).toBeLessThan(luminance(pale));
  // The accents' own brightnesses are far apart; the orb's body is not.
  expect(luminance(main)).toBeGreaterThan(0.17);
  expect(luminance(main)).toBeLessThan(0.32);
});

it("keeps the accent's hue: indigo stays blue, green stays green", () => {
  const [r, g, b] = orbColors({ primary: "#4F56E5", isDark: false }).main;
  expect(b).toBeGreaterThan(Math.max(r, g));
  const green = orbColors({ primary: "#2A6C02", isDark: false }).main;
  expect(green[1]).toBeGreaterThan(Math.max(green[0], green[2]));
  expect(orbHex([1, 0.5, 0])).toBe("#ff8000");
});
