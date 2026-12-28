/** How wide the composer draws a row of maths, in points on the screen. */
import { spacedDraftMath } from "@/lib/math/keyboard/draftText";
import { readGroup } from "@/lib/math/latexGroups";
import { parseSimpleLatex } from "@/lib/math/latexParse";
import { layoutMath } from "@/lib/math/layout";

/** A fraction's bar is at least this wide, at every text size (mathDraftStyles `frac`). */
export const FRACTION_MIN_WIDTH = 28;
/** The padding of a fraction's box, and of the text before and after it. */
const BESIDE_FRACTION = 10;

function textWidth(latex: string, size: number, fontScale: number): number {
  return fontScale * layoutMath(parseSimpleLatex(latex), size).width;
}

/**
 * The composer draws a fraction's top and bottom at the row's own size, to be tapped and edited,
 * where a reply draws them smaller: each is measured as the wider of its two parts.
 */
export function draftRowWidth(row: string, size: number, fontScale: number): number {
  let latex = spacedDraftMath(row);
  let fixed = 0;
  for (let at = latex.lastIndexOf("\\frac"); at >= 0; at = at ? latex.lastIndexOf("\\frac", at - 1) : -1) {
    const top = readGroup(latex, at + "\\frac".length, "{", "}");
    const bottom = top && readGroup(latex, top.next, "{", "}");
    if (!bottom) continue;
    const parts = [latex.slice(at + "\\frac{".length, top.next - 1), latex.slice(top.next + 1, bottom.next - 1)];
    const widths = parts.map((part) => textWidth(part, size, fontScale));
    const width = Math.max(...widths);
    fixed += Math.max(0, FRACTION_MIN_WIDTH - width) + BESIDE_FRACTION;
    latex = `${latex.slice(0, at)}{${parts[widths.indexOf(width)]}}${latex.slice(bottom.next)}`;
  }
  return fixed + textWidth(latex, size, fontScale);
}
