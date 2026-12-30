/**
 * The live talk orb's four colours, from the user's accent: the accent's own hue, a deeper one
 * under it, and two lighter ones for the clouds. Worked out in OKLCH, where one lightness looks equally
 * bright in every hue, so a green orb glows no harder than an indigo one.
 */
type Rgb = [number, number, number];

export type OrbColors = { deep: Rgb; main: Rgb; light: Rgb; pale: Rgb };

/** The strongest colour the orb takes; a quiet accent (mocha, slate) keeps its own. */
const MOST_CHROMA = 0.19;
/** The clouds lean this far from the accent: indigo towards purple, never to another colour. */
const LEAN = (14 * Math.PI) / 180;

const toLinear = (c: number) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const fromLinear = (c: number) => (c <= 0.0031308 ? c * 12.92 : 1.055 * c ** (1 / 2.4) - 0.055);

function chromaAndHue(hex: string): { chroma: number; hue: number } {
  const channel = (at: number) => toLinear(parseInt(hex.slice(at, at + 2), 16) / 255);
  const [r, g, b] = [channel(1), channel(3), channel(5)];
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
  const y = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
  return { chroma: Math.hypot(a, y), hue: Math.atan2(y, a) };
}

function rgb(lightness: number, chroma: number, hue: number): Rgb {
  const a = chroma * Math.cos(hue);
  const y = chroma * Math.sin(hue);
  const l = (lightness + 0.3963377774 * a + 0.2158037573 * y) ** 3;
  const m = (lightness - 0.1055613458 * a - 0.0638541728 * y) ** 3;
  const s = (lightness - 0.0894841775 * a - 1.291485548 * y) ** 3;
  const linear: Rgb = [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ];
  return linear.map((c) => fromLinear(Math.min(1, Math.max(0, c)))) as Rgb;
}

export function orbColors({ primary, isDark }: { primary: string; isDark: boolean }): OrbColors {
  const { chroma, hue } = chromaAndHue(primary);
  // Dark mode's accents are pale, for text on a dark page; the orb wants the colour itself.
  const strong = Math.min(MOST_CHROMA, chroma * (isDark ? 2 : 1.15));
  return {
    deep: rgb(0.46, strong * 1.05, hue),
    main: rgb(0.62, strong, hue),
    light: rgb(0.75, strong * 0.8, hue + LEAN),
    pale: rgb(0.87, strong * 0.42, hue),
  };
}

export const orbHex = (color: Rgb) =>
  // eslint-disable-next-line no-restricted-syntax -- worked out from the theme's own accent, above
  `#${color.map((c) => Math.round(c * 255).toString(16).padStart(2, "0")).join("")}`;
