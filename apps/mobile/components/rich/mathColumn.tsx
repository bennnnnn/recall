import { createContext, type ReactElement, type ReactNode, useContext } from "react";
import { Dimensions, PixelRatio, View } from "react-native";

import { WORK_INDENT } from "@/components/markdown/markdownContentStyles";
import { scaled } from "@/components/rich/mathText/context";
import { splitInlineMath } from "@/lib/markdown/inlineMath";
import { splitWorkoutNote } from "@/lib/markdown/workoutSection";
import { fittedIndent, inlineMathNeedsScroll, layoutMath } from "@/lib/math/layout";
import { fixImplicitExponents } from "@/lib/math/normalizeImplicit";
import { parseSimpleLatex } from "@/lib/math/text";
import { readingWidth } from "@/lib/theme/space";

const ColumnInset = createContext(0);

/**
 * Draws its children `inset` points in from the reply's left edge: a worked solution's
 * lines start at `WORK_INDENT`. A formula there has that much less room before it reaches
 * the right edge, so it scrolls when it is wider than what is left; judged against the whole
 * column, a line of working 30 points too wide was cut off at the edge ("∫cos((").
 */
export function MathColumn({ inset, children }: { inset: number; children: ReactNode }) {
  const outer = useContext(ColumnInset);
  return <ColumnInset.Provider value={outer + inset}>{children}</ColumnInset.Provider>;
}

/** How far in from the reply's left edge the formula is drawn. */
export function useMathColumnInset(): number {
  return useContext(ColumnInset);
}

/**
 * The indent for working lines that are each one formula (`latexLines`), at the size and
 * text scale ``MathText`` draws them: `indent` while the widest fits after it, less as it
 * grows (``fittedIndent``). Read outside a component (a markdown rule), so the window's
 * size and the text scale are read here, as ``useWindowDimensions`` would give them.
 */
export function formulaLinesIndent(latexLines: string[], indent: number, fontSize: number): number {
  const fontScale = PixelRatio.getFontScale();
  const widest = Math.max(0, ...latexLines.map((latex) => formulaWidth(latex, fontSize, fontScale)));
  return fittedIndent(indent, widest, readingWidth(Dimensions.get("window").width));
}

function formulaWidth(latex: string, fontSize: number, fontScale: number): number {
  return scaled(layoutMath(parseSimpleLatex(fixImplicitExponents(latex.trim())), fontSize).width, fontScale);
}

/**
 * Whether a formula may be wider than its line, so ``MathText`` scrolls it sideways: wider
 * than the line less the working column's indent, the most a column takes. A scroller is a
 * View, and a View in a sentence's Text (Text > Text > View) is what iOS lays out as 0×0:
 * "adding the atomic masses: $8(12.011) + … = 194.19\ \text{g/mol}$ ☕" showed "adding the
 * atomic masses: ☕" (live, 2026-11-15). Such a formula is hosted outside the Text, as a
 * raised or stacked one is.
 */
export function formulaMayScroll(latex: string, fontSize: number): boolean {
  const fontScale = PixelRatio.getFontScale();
  const room = readingWidth(Dimensions.get("window").width) - WORK_INDENT;
  // Asked of every formula in a paragraph each time a streamed reply's text changes, by
  // the paragraph, its text runs and its inline flow: each answer is laid out once.
  const key = `${fontSize}|${fontScale}|${room}|${latex}`;
  const known = scrollsByFormula.get(key);
  if (known !== undefined) return known;
  if (scrollsByFormula.size >= SCROLL_CACHE_SIZE) scrollsByFormula.clear();
  const scrolls = inlineMathNeedsScroll(formulaWidth(latex, fontSize, fontScale), room);
  scrollsByFormula.set(key, scrolls);
  return scrolls;
}

/** Enough for every formula of a long chat; cleared whole when full, and at sign-out: its
 * keys are the account's formulas. */
const SCROLL_CACHE_SIZE = 500;
const scrollsByFormula = new Map<string, boolean>();

/** Forget every formula's width (``signOutCleanup``). */
export function clearFormulaWidthCache(): void {
  scrollsByFormula.clear();
}

/** Whether `text` (words and ``$…$`` maths) holds a formula that may scroll. */
export function holdsWideFormula(text: string, fontSize: number): boolean {
  return splitInlineMath(text).some((part) => part.type === "math" && formulaMayScroll(part.value, fontSize));
}

/**
 * How far a line of working (words and ``$…$`` maths, as written) moves left into its
 * column's `indent` so its widest formula fits the line before it scrolls; 0 while it fits
 * after the indent. Only formulas scroll: words wrap, and a move's note (" — subtract 3")
 * has a row of its own, so neither is measured.
 */
function workingLinePull(line: string, indent: number, fontSize: number): number {
  const fontScale = PixelRatio.getFontScale();
  const formulas = splitInlineMath(splitWorkoutNote(line).state).filter((part) => part.type === "math");
  const widest = Math.max(0, ...formulas.map((part) => formulaWidth(part.value, fontSize, fontScale)));
  return indent - fittedIndent(indent, widest, readingWidth(Dimensions.get("window").width));
}

/**
 * A line of working moved left into its column's `indent` when it would not fit after it
 * (``workingLinePull``). Its formulas are told the column they now start in, so they scroll
 * only past the line. A line that fits is returned as it is.
 */
export function fitWorkingLine(line: ReactElement, text: string, indent: number, fontSize: number): ReactElement {
  const pull = workingLinePull(text, indent, fontSize);
  if (pull <= 0) return line;
  return (
    <View key={line.key ?? undefined} style={{ marginLeft: -pull }}>
      <MathColumn inset={-pull}>{line}</MathColumn>
    </View>
  );
}
