import {
  MATH_KEYBOARD_SYMBOLS,
  MATH_PAD_KEYS,
  type MathKeyboardGroup,
  type MathKeyboardSymbol,
} from "@/lib/math/keyboard/catalog";

export type PadCell =
  | { kind: "insert"; spec: MathKeyboardSymbol }
  | { kind: "left" }
  | { kind: "right" }
  | { kind: "backspace" };

/** Every page is the same 6 × 6 grid, so every key is the same size. */
export const PAD_ROWS = 6;

export type SymbolPage = Exclude<MathKeyboardGroup, "converter" | "pad">;

/**
 * Key ids, row by row. The last row holds three keys and then ← → ⌫, which
 * sit in the same place on every page.
 *
 * Basics, Trig, Calc and Stats are calculators: the page's own keys on top and down the
 * left, digits and the four operations on the right in the same places, so `2x + 3 = 7` or
 * `sin(30)` needs no page switch. A key's close relations open when it is held (`holds.ts`).
 */
const PAGES: Record<SymbolPage, readonly (readonly string[])[]> = {
  basics: [
    ["frac", "sqrt", "sq", "sup", "parens", "log"],
    ["var-x", "var-y", "digit-7", "digit-8", "digit-9", "div"],
    ["lt", "gt", "digit-4", "digit-5", "digit-6", "times"],
    ["leq", "geq", "digit-1", "digit-2", "digit-3", "minus"],
    ["pi", "comma", "digit-0", "digit-dot", "eq", "plus"],
    ["ln", "percent", "pm"],
  ],
  symbols: [
    ["neq", "approx", "equiv", "imag", "ratio", "var-z"],
    ["brackets", "braces", "floor", "ceil", "mod", "therefore"],
    ["angle", "triangle", "perp", "parallel", "cong", "sim"],
    ["in", "notin", "subset", "subseteq", "cup", "cap"],
    ["emptyset", "naturals", "integers", "rationals", "reals", "forall"],
    ["exists", "implies", "iff"],
  ],
  trig: [
    ["sin", "cos", "tan", "cot", "sec", "csc"],
    ["arcsin", "arccos", "digit-7", "digit-8", "digit-9", "div"],
    ["arctan", "theta", "digit-4", "digit-5", "digit-6", "times"],
    ["deg", "sqrt", "digit-1", "digit-2", "digit-3", "minus"],
    ["pi", "pi-over-4", "digit-0", "digit-dot", "eq", "plus"],
    ["var-x", "sup", "frac"],
  ],
  calc: [
    ["int", "dint", "der", "lim", "sum", "dx"],
    ["var-x", "infty", "digit-7", "digit-8", "digit-9", "div"],
    ["euler", "ln", "digit-4", "digit-5", "digit-6", "times"],
    ["sup", "sqrt", "digit-1", "digit-2", "digit-3", "minus"],
    ["parens", "frac", "digit-0", "digit-dot", "eq", "plus"],
    ["partial-x", "prime", "to"],
  ],
  stats: [
    ["stat-mean", "stat-median", "stat-sum", "stat-min", "stat-max", "stat-count"],
    ["stat-stdev", "stat-variance", "digit-7", "digit-8", "digit-9", "div"],
    ["sqrt", "sup", "digit-4", "digit-5", "digit-6", "times"],
    ["parens", "comma", "digit-1", "digit-2", "digit-3", "minus"],
    ["binom", "percent", "digit-0", "digit-dot", "eq", "plus"],
    ["perm", "frac", "fact"],
  ],
  greek: [
    ["alpha", "beta", "gamma", "delta", "epsilon", "zeta"],
    ["eta", "theta", "iota", "kappa", "lambda", "mu"],
    ["nu", "xi", "pi", "rho", "sigma", "tau"],
    ["upsilon", "phi", "chi", "psi", "omega", "Gamma"],
    ["Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma"],
    ["Phi", "Psi", "Omega"],
  ],
};

const SPECS = new Map(
  [...MATH_KEYBOARD_SYMBOLS, ...MATH_PAD_KEYS].map((spec) => [spec.id, spec] as const),
);

export function mathKeySpec(id: string): MathKeyboardSymbol {
  const found = SPECS.get(id);
  if (!found) throw new Error(`missing math key ${id}`);
  return found;
}

const CONTROLS: readonly PadCell[] = [{ kind: "left" }, { kind: "right" }, { kind: "backspace" }];

/** The page's rows, with ← → ⌫ closing the last one. */
export function padRows(page: SymbolPage): PadCell[][] {
  const rows = PAGES[page];
  return rows.map((ids, r) => {
    const cells: PadCell[] = ids.map((id) => ({ kind: "insert", spec: mathKeySpec(id) }));
    return r === rows.length - 1 ? [...cells, ...CONTROLS] : cells;
  });
}
