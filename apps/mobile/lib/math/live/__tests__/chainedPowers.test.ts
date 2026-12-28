import { MATH_KEYBOARD_SYMBOLS, spliceMathInsert } from "@/lib/math/keyboard/catalog";
import { liveAnswer } from "@/lib/math/live/answer";

/** What the calculator shows after a value, a key and a second power key (2026-12-27: `2^{2}^{-1}` had no answer). */
const VALUES: [string, number][] = [["2", 2], ["2\\frac{1}{2}", 2.5], ["\\log_{10}(1000)", 3], ["\\sin(30^{\\circ})", 0.5], ["mean(1,3)", 2], [".5", 0.5], ["1.5", 1.5], ["(1+1)", 2], ["\\frac{1}{2}", 0.5], ["\\sqrt{4}", 2], ["|2|", 2], ["3+|1-3|", 2], ["\\lfloor 2.5\\rfloor", 2], ["\\lceil 1.5\\rceil", 2]];
const MARKS: [string, (v: number) => number][] = [["sq", (v) => v ** 2], ["cube", (v) => v ** 3], ["inverse", (v) => 1 / v], ["percent", (v) => v / 100]];

function press(text: string, id: string): string {
  const at = text.length - 1;
  return spliceMathInsert(text, { start: at, end: at }, MATH_KEYBOARD_SYMBOLS.find((s) => s.id === id)!).text;
}
function shown(draft: string): number {
  const spoken = liveAnswer(draft, "undefined")?.spoken ?? "";
  const plain = spoken.split(/[≈=]/).at(-1)!.replace(/[,\s]/g, "");
  const [top, bottom = "1"] = plain.split("/");
  return Number(top || NaN) / Number(bottom);
}

const CASES = VALUES.flatMap(([typed, value]) =>
  MARKS.flatMap(([first, one]) => MARKS.slice(0, 3).map(([second, two]) => [typed, first, second, (typed.startsWith("3+") ? 3 : 0) + two(one(value))] as const)));

it.each(CASES)("%s, %s, %s", (typed, first, second, expected) => {
  const draft = press(press(`$${typed}$`, first), second);
  expect({ draft, near: Math.abs(shown(draft) / expected - 1) < 0.01 }).toEqual({ draft, near: true });
});

// A factor in front is not part of the value: ½(3)², then x⁻¹, is ½ × 1/9.
it.each<[string, number, number]>([["\\frac{1}{2}(3)", 0.5, 3], ["\\sqrt{4}(3)", 2, 3], ["(2)(3)", 2, 3], ["4|3|", 4, 3]])("%s keeps its first factor", (typed, factor, value) => {
  expect(shown(press(press(`$${typed}$`, "sq"), "inverse")) / (factor / value ** 2)).toBeCloseTo(1, 6);
  expect(shown(press(press(`$${typed}$`, "cube"), "sq")) / (factor * value ** 6)).toBeCloseTo(1, 6);
});

it("keeps a radians mark with its number", () => {
  const inside = (text: string, id: string) =>
    spliceMathInsert(text, { start: text.length - 2, end: text.length - 2 }, MATH_KEYBOARD_SYMBOLS.find((s) => s.id === id)!).text;
  expect(shown(inside(inside("$\\sin(2\\mathrm{rad})$", "sq"), "inverse"))).toBeCloseTo(Math.sin(1 / 4), 6);
});

// `!` goes on the whole of a value too, and a second mark on it.
it.each<[string, string[], number]>([
  ["2", ["cube", "fact"], 40320], ["3", ["fact", "fact"], 720], ["3", ["fact", "sq"], 36], ["4", ["sq", "percent"], 0.16], ["2\\frac{1}{2}", ["percent"], 0.025],
  ["3", ["fact", "percent"], 0.06], ["2", ["sq", "fact", "inverse"], 1 / 24], ["(1+1)", ["sq", "fact"], 24],
])("%s, %j", (typed, keys, expected) => {
  const draft = keys.reduce(press, `$${typed}$`);
  expect({ draft, near: Math.abs(shown(draft) / expected - 1) < 0.01 }).toEqual({ draft, near: true });
});

it.each<[string, number]>([["deg", 8 * Math.PI / 180], ["rad", 8]])("sin of 2³, %s", (id, angle) => {
  const inside = (text: string, key: string) =>
    spliceMathInsert(text, { start: text.length - 2, end: text.length - 2 }, MATH_KEYBOARD_SYMBOLS.find((s) => s.id === key)!).text;
  expect(shown(inside(inside("$\\sin(2)$", "cube"), id))).toBeCloseTo(Math.sin(angle), 6);
});

// Every key of the pad after a value that ends on a power: none writes a second mark onto it.
it.each(MATH_KEYBOARD_SYMBOLS.map((s) => s.id))("%s after 2³ marks the whole of it", (id) => {
  expect(press("$2^{3}$", id)).not.toMatch(/2\^\{3\}(?:\^|!|\\%|\\mathrm\{rad\})/);
});

// Powers typed or pasted without their boxes.
it.each<[string, string, number]>([
  ["2^10", "inverse", 1 / 1024], ["2^-1", "sq", 0.25], ["2^.5", "sq", 2], ["4^1.5", "inverse", 1 / 8], ["2^2", "cube", 64],
])("%s, %s", (typed, id, expected) => {
  const draft = press(`$${typed}$`, id);
  expect({ draft, value: Number(shown(draft).toPrecision(3)) }).toEqual({ draft, value: Number(expected.toPrecision(3)) });
});
