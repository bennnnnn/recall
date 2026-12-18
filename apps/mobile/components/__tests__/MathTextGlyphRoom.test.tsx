/**
 * No box a formula's glyphs sit in is capped at their estimated width. Yoga measures a Text
 * at most as wide as the View holding it, and a phone draws glyphs a hair wider than their
 * design advances (pixel snapping, hinting): on the S23 (3.1875 px per point) a radicand
 * box exactly "109" wide wrapped its 9 onto a second line the box's height cut off, `√10`,
 * and `F_{net}` lost its t (2026-12-17). A box may set a floor (`minWidth`), never a cap.
 */
import { Dimensions, StyleSheet } from "react-native";
import { render } from "@testing-library/react-native";

import { MathText } from "@/components/rich/MathText";
import type { Element } from "./support/mathInk";

/** Every sized View (a numeric `width`) that holds a Text, by its testID. */
function cappedTextBoxes(node: Element | string | null, found: string[] = []): string[] {
  if (node == null || typeof node === "string") return found;
  const style = (StyleSheet.flatten(node.props.style as object) ?? {}) as Record<string, unknown>;
  if (node.type === "View" && typeof style.width === "number" && holdsText(node)) {
    found.push(String(node.props.testID ?? "View"));
  }
  for (const child of node.children ?? []) cappedTextBoxes(child, found);
  return found;
}

function holdsText(node: Element): boolean {
  return (node.children ?? []).some(
    (child) => typeof child !== "string" && (child.type === "Text" || holdsText(child)),
  );
}

describe("MathText glyph room", () => {
  beforeEach(() => {
    jest.spyOn(Dimensions, "get").mockReturnValue({ width: 360, height: 780, scale: 3.1875, fontScale: 1 });
  });
  afterEach(() => jest.restoreAllMocks());

  it.each([
    String.raw`F_{net} = \sqrt{109}`,
    String.raw`F_{\text{net}} = \sqrt{36}`,
    String.raw`F_{net} = \sqrt{F_{\parallel}^2 + F_3^2}`,
    String.raw`\theta = \arctan\left(\frac{3}{10}\right)`,
    String.raw`\theta = \arctan\left(\frac{F_3}{F_\parallel}\right)`,
    String.raw`\frac{v_{2x}^2}{2a}`,
    String.raw`x^{1/2} + e^{-x^2}`,
    String.raw`\sqrt[n+1]{x} + \sqrt[3]{27}`,
    String.raw`\hat{x} + \vec{F}_{net} + \overline{AB}`,
    String.raw`\frac{\sqrt{109}}{10} = x_{max}`,
  ])("never caps a glyph run's box: %s", async (latex) => {
    const view = await render(<MathText latex={latex} fontSize={17} />);
    expect(cappedTextBoxes(view.toJSON() as Element | null)).toEqual([]);
  });
});
