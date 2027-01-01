import type { LiteElement } from "mathjax-full/js/adaptors/lite/Element.js";
import type { LiteBase } from "mathjax-full/js/adaptors/liteAdaptor.js";

/**
 * MathJax joins the ends of a stretchy glyph with a scaled path cropped by
 * a nested SVG. On iOS those viewports can paint at the origin of the glyph,
 * across its contents. Express the same 1:1 crop in parent coordinates.
 * Only glyph tiles have this shape. Keep the root and table viewports intact.
 */
export function flattenStretchGlyphs(adaptor: LiteBase, container: LiteElement): void {
  let index = 0;
  for (const tile of adaptor.tags(container, "svg").slice(1)) {
    const { x, y, width, height, viewBox } = tile.attributes;
    if (typeof viewBox !== "string" || !Number.isFinite(+x) || !Number.isFinite(+y)) continue;
    const [left, top, w, h] = viewBox.split(" ").map(Number);
    if (w !== +width || h !== +height || !Number.isFinite(left) || !Number.isFinite(top)) continue;

    const id = `mjx-tile-${index++}`;
    const rect = adaptor.node("rect", { x: left, y: top, width, height });
    const clip = adaptor.node("clipPath", { id }, [rect]);
    const glyph = adaptor.node("g", { "clip-path": `url(#${id})` }, adaptor.childNodes(tile));
    const transform = `translate(${x - left},${y - top})`;
    adaptor.replace(adaptor.node("g", { transform }, [adaptor.node("defs", {}, [clip]), glyph]), tile);
  }
}
