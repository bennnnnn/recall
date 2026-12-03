/**
 * A figure's number as the rounding rule writes it (the server's `services/stem/rounding_rule.py`,
 * owner 2026-11-18 and 2026-11-25): a whole number stays whole (45, 3); any other to two
 * decimal places, zeros kept (36.87, 2.25, 2.50); one below 0.1 that two places would cut
 * keeps three significant figures (0.0649); a 5 rounds up, away from zero; no thousands
 * separators. Floating noise goes first, at twelve significant figures (0.1 + 0.2 is 0.30).
 *
 * The rule's power of ten (from 10⁹, below 0.001) is left out: no angle or tick reaches it,
 * and such a value is written in full.
 */

const PLACES = 2;
const SMALL_FIGURES = 3;
const SMALL_BELOW = 0.1;
const NOISE_FIGURES = 12;

/** `x` (finite, not negative) as a plain decimal string, never in e-notation. */
function plainDecimal(x: number): string {
  const [mantissa = "0", power = "0"] = String(x).split("e");
  const [whole = "0", fraction = ""] = mantissa.split(".");
  const digits = whole + fraction;
  const point = whole.length + Number(power);
  if (point <= 0) return `0.${"0".repeat(-point)}${digits}`;
  if (point >= digits.length) return digits + "0".repeat(point - digits.length);
  return `${digits.slice(0, point)}.${digits.slice(point)}`;
}

/** A string of decimal digits plus one. */
function increment(digits: string): string {
  const out = digits.split("");
  for (let i = out.length - 1; i >= 0; i -= 1) {
    if (out[i] !== "9") {
      out[i] = String(Number(out[i]) + 1);
      return out.join("");
    }
    out[i] = "0";
  }
  return `1${out.join("")}`;
}

/** A plain decimal string, half up to `places` decimals, its zeros kept. */
function roundPlaces(plain: string, places: number): string {
  const [whole = "0", fraction = ""] = plain.split(".");
  let kept = whole + fraction.slice(0, places).padEnd(places, "0");
  if ((fraction[places] ?? "0") >= "5") kept = increment(kept);
  const cut = kept.length - places;
  const head = kept.slice(0, cut).replace(/^0+(?=\d)/, "") || "0";
  return places > 0 ? `${head}.${kept.slice(cut)}` : head;
}

/** How many places put `figures` significant figures on a positive plain decimal below 1. */
function placesForFigures(plain: string, figures: number): number {
  const zeros = /^0\.(0*)/.exec(plain)?.[1]?.length ?? 0;
  return zeros + figures;
}

/** Three significant figures of a positive value below 0.1, re-rounded if it carried (0.1000). */
function smallFigures(plain: string): string {
  const places = placesForFigures(plain, SMALL_FIGURES);
  const shown = roundPlaces(plain, places);
  return placesForFigures(shown, SMALL_FIGURES) < places ? roundPlaces(plain, places - 1) : shown;
}

/** `value` as a figure's label writes it: `45`, `36.87`, `2.50`, `-3`, `0.0649`. */
export function ruleNumberText(value: number): string {
  if (!Number.isFinite(value)) return "";
  const number = Number(value.toPrecision(NOISE_FIGURES));
  if (Number.isInteger(number)) return String(number === 0 ? 0 : number);
  const size = Math.abs(number);
  const plain = plainDecimal(size);
  let shown = roundPlaces(plain, PLACES);
  if (size < SMALL_BELOW && Number(shown) !== size) shown = smallFigures(plain);
  return number < 0 && Number(shown) !== 0 ? `-${shown}` : shown;
}
