import type { MathKeyboardSymbol } from "@/lib/math/keyboard/catalog";
import { mathKeySpec, type SymbolPage } from "@/lib/math/keyboard/pages";

/** What a key offers when held, by its id: the same on every page, so a hold is learned once. */
const HOLDS: Readonly<Record<string, readonly string[]>> = {
  sqrt: ["cbrt", "nroot"],
  sq: ["cube", "inverse"],
  sup: ["sub"],
  parens: ["abs", "brackets", "braces"],
  "var-x": ["var-a", "var-b", "var-c", "var-n", "var-t"],
  "var-y": ["var-z"],
  plus: ["pm"],
  eq: ["neq", "approx"],
  log: ["logn", "tenpow"],
  ln: ["euler", "e-const"],
  sin: ["sinh", "arcsinh"],
  cos: ["cosh", "arccosh"],
  tan: ["tanh", "arctanh"],
  cot: ["arccot", "coth"],
  sec: ["arcsec", "sech"],
  csc: ["arccsc", "csch"],
  deg: ["rad"],
  pi: [
    "pi-over-6", "pi-over-4", "pi-over-3", "pi-over-2", "two-pi-over-3",
    "three-pi-over-4", "five-pi-over-6", "three-pi-over-2", "two-pi",
  ],
  int: ["iint", "iiint", "oint"],
  der: ["der2", "ddt", "ddv"],
  lim: ["lim-right", "lim-left", "to"],
  sum: ["prod"],
  dx: ["dy", "dt"],
  euler: ["e-const", "tenpow"],
  "partial-x": ["partial-y", "partial", "nabla", "vec"],
  implies: ["iff"],
  nu: ["upsilon"],
};

/** Where a page lacks a key its neighbours have in sight: y and z beside x, log beside ln, the letters angles go by beside θ (the Greek page has them all). */
const ON_PAGE: Partial<Record<SymbolPage, Readonly<Record<string, readonly string[]>>>> = {
  trig: {
    "var-x": ["var-y", "var-t", "var-n", "var-a", "var-b", "var-c"],
    theta: ["alpha", "beta", "gamma", "delta", "phi", "omega", "lambda", "mu", "Delta"],
  },
  calc: { "var-x": ["var-y", "var-t", "var-n", "var-a", "var-b", "var-c"], ln: ["log", "logn"] },
};

/** The keys a held key opens on this page, or none. */
export function heldKeys(page: SymbolPage, id: string): MathKeyboardSymbol[] {
  return (ON_PAGE[page]?.[id] ?? HOLDS[id] ?? []).map(mathKeySpec);
}
