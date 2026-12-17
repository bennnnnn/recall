/** What every math segment renderer reads, and the text faces derived from it. */
import { MATH_FONT, mathFace } from "@/lib/theme/fonts";
import { SCRIPT_RATIO, type MathLayout } from "@/lib/math/layout";
import type { MathTextStyles } from "@/components/rich/mathText/styles";

export type RenderCtx = {
  styles: MathTextStyles;
  color: string;
  inFrac?: boolean;
  textStyle?: object;
  /** Device font scale only. Layout pixels are already at `em`. */
  fontScale: number;
  em: number;
  /** The row's last run gets real room to lean into (`RunPad.lean`): the composer's draft,
   * and a formula in a scroll, whose viewport would cut off ink past the content's end. */
  leanLast?: boolean;
  /** The runs drawn now are nested in a Text (a formula of glyph runs, a fraction side
   * drawn as one Text): that Text is their box, not each run (`RunPad.edge`). */
  inText?: boolean;
};

export function scaled(px: number, fontScale: number): number {
  return px * fontScale;
}

/**
 * The width of a box glyphs are drawn in, `px` laid out: a floor, never a cap. Yoga measures
 * a Text at most as wide as the View holding it, and a phone draws glyphs a hair wider than
 * the advances the layout adds up (pixel snapping: 3.1875 px a point on the S23). Capped at
 * the estimate, a box wrapped its last glyph onto a second line its height cut off: `\sqrt{109}`
 * drew √10 and `F_{\text{net}}` lost its t (2026-12-17).
 */
export function glyphRoom(px: number, fontScale: number): { minWidth: number } {
  return { minWidth: scaled(px, fontScale) };
}

export function runStyle(ctx: RenderCtx): object {
  if (ctx.textStyle) return ctx.textStyle;
  return ctx.inFrac ? ctx.styles.fracPart : ctx.styles.base;
}

/** Face at `em`, used when a script is smaller than the stylesheet's 16px sizes. */
export function faceAt(ctx: RenderCtx, em: number, lineOverFont: number): object {
  return {
    ...mathFace(MATH_FONT),
    fontSize: em,
    lineHeight: em * lineOverFont,
    color: ctx.color,
  };
}

/** How far a laid-out script moves off the baseline: up when raised, down when dropped. */
export function scriptShift(node: MathLayout | undefined, ctx: RenderCtx, placed: boolean): number {
  return placed
    ? 0
    : ((node?.raise ?? 0) > 0 ? -(node?.raise ?? 0) : (node?.drop ?? 0)) * ctx.fontScale;
}

export function scriptTextStyle(node: MathLayout | undefined, ctx: RenderCtx, placed = false): object {
  const fontSize = node?.fontSize ?? ctx.em * SCRIPT_RATIO;
  const shift = scriptShift(node, ctx, placed);
  return {
    ...mathFace(MATH_FONT),
    fontSize,
    lineHeight: node?.lineHeight ?? fontSize * 1.15,
    color: ctx.color,
    transform: [{ translateY: shift }],
  };
}
