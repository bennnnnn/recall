import { latexToHtmlSvg, latexToSvgMath } from "@/lib/math/svgMath";

describe("stretchable MathJax symbols on native screens", () => {
  it.each([
    String.raw`a^n = \underbrace{a \times a \times \cdots \times a}_{n \text{ factors}}`,
    String.raw`\overbrace{x+y+z}^{s}`,
    String.raw`\overrightarrow{ABCD}`,
    String.raw`\left(\begin{matrix}a\\b\\c\\d\\e\end{matrix}\right)`,
  ])("keeps each clipped extender in its own position for %s", async (tex) => {
    const html = await latexToHtmlSvg(tex, true);
    const native = (await latexToSvgMath(tex, true))?.svg ?? "";
    const tiles = [...(html ?? "").matchAll(/<svg width="([\d.]+)" height="([\d.]+)" ([^>]+)>/g)];
    expect(tiles.length).toBeGreaterThan(0);
    expect(native.match(/<svg\b/g)).toHaveLength(1);
    expect(native.match(/<path\b/g)).toEqual(html?.match(/<path\b/g));
    const ids = [...native.matchAll(/<clipPath id="([^"]+)"/g)].map((m) => m[1]);
    expect(new Set(ids).size).toBe(tiles.length);
    for (const [i, tile] of tiles.entries()) {
      const [, width, height, attrs] = tile;
      const x = Number(/x="([^"]+)"/.exec(attrs)?.[1]);
      const y = Number(/y="([^"]+)"/.exec(attrs)?.[1]);
      const [left, top] = /viewBox="([^"]+)"/.exec(attrs)![1].split(" ").map(Number);
      expect(native).toContain(`translate(${x - left},${y - top})`);
      expect(native).toContain(`clip-path="url(#${ids[i]})"`);
      expect(native).toContain(`<rect x="${left}" y="${top}" width="${width}" height="${height}"`);
    }
  });

  it("leaves ordinary formula paths alone", async () => {
    const output = await latexToSvgMath(String.raw`x^2+\frac{1}{2}`, true);
    expect(output?.svg).toContain("<path");
    expect(output?.svg).not.toContain("clipPath");
  });
});
