import { processColor } from "react-native";
import { render } from "@testing-library/react-native";

import { Icon } from "../Icon";
import { GLYPHS } from "../glyphs.generated";
import { lightTheme as mockLightTheme } from "@/lib/theme/colors";

jest.mock("@/lib/theme/colors", () => ({
  ...jest.requireActual("@/lib/theme/colors"),
  useTheme: () => mockLightTheme,
}));

describe("Icon", () => {
  it("exposes which glyph it drew", async () => {
    const { getByTestId } = await render(<Icon name="trash" testID="i" />);
    expect(getByTestId("i").props.name).toBe("trash");
  });

  it("defaults size to 20", async () => {
    const { getByTestId } = await render(<Icon name="copy" testID="i" />);
    expect(getByTestId("i").props.size).toBe(20);
  });

  it("uses the ink color by default (theme text)", async () => {
    const { getByTestId } = await render(<Icon name="copy" testID="i" />);
    expect(getByTestId("i").props.color).toBe(mockLightTheme.text);
  });

  it("respects an explicit color", async () => {
    const { getByTestId } = await render(<Icon name="copy" color="#ff0000" testID="i" />);
    expect(getByTestId("i").props.color).toBe("#ff0000");
  });

  it("draws every Lucide node of the glyph", async () => {
    const view = await render(<Icon name="share" testID="i" />);
    const svg = view.toJSON() as { children: { children: unknown[] }[] };
    // View > RNSVGSvgView > RNSVGGroup > shapes
    const group = (svg.children[0] as { children: { children: unknown[] }[] }).children[0];
    expect(group.children).toHaveLength(GLYPHS.share.length);
  });

  it("keeps the same on-screen line weight at every row size", async () => {
    const small = await render(<Icon name="check" size={20} testID="a" />);
    const large = await render(<Icon name="check" size={24} testID="b" />);
    const stroke = (tree: unknown) =>
      (tree as { children: { props: { strokeWidth: number } }[] }).children[0].props.strokeWidth;
    // 1.5pt on screen: 1.5 * 24 / size in the 24-unit drawing.
    expect(stroke(small.toJSON())).toBeCloseTo(1.8);
    expect(stroke(large.toJSON())).toBeCloseTo(1.5);
  });

  it("draws the scanner as a camera frame round a solid lens", async () => {
    const view = await render(<Icon name="scanner" color="#123456" testID="i" />);
    const svg = view.toJSON() as { children: { children: { children: { type: string }[] }[] }[] };
    expect(svg.children[0].children[0].children.map((shape) => shape.type)).toEqual([
      "RNSVGPath",
      "RNSVGPath",
      "RNSVGCircle",
    ]);
  });

  it.each(["more-vertical", "more-horizontal"] as const)("draws %s as three solid dots", async (name) => {
    const view = await render(<Icon name={name} color="#123456" testID="i" />);
    const svg = view.toJSON() as { children: { children: { children: unknown[] }[] }[] };
    const dots = svg.children[0].children[0].children as { type: string; props: { cx: unknown; cy: unknown; fill?: unknown; stroke?: unknown } }[];
    expect(dots.map((dot) => dot.type)).toEqual(["RNSVGCircle", "RNSVGCircle", "RNSVGCircle"]);
    for (const dot of dots) {
      expect(dot.props.fill).toEqual({ type: 0, payload: processColor("#123456") });
      expect(dot.props.stroke).toBeNull();
    }
    const at = [5, 12, 19];
    expect(dots.map((dot) => [Number(dot.props.cx), Number(dot.props.cy)])).toEqual(
      at.map((along) => (name === "more-vertical" ? [12, along] : [along, 12])),
    );
    expect(name in GLYPHS).toBe(false);
  });

  it("draws pause as two solid bars in the icon's ink, not four outlined lines", async () => {
    const view = await render(<Icon name="pause" color="#123456" testID="i" />);
    const svg = view.toJSON() as { children: { children: { children: unknown[] }[] }[] };
    const shapes = svg.children[0].children[0].children as {
      type: string;
      props: { fill?: unknown; stroke?: unknown };
    }[];
    expect(shapes).toHaveLength(2);
    for (const shape of shapes) {
      expect(shape.type).toBe("RNSVGRect");
      // Filled in the ink, with no outline.
      expect(shape.props.fill).not.toBeNull();
      expect(shape.props.stroke).toBeNull();
    }
    expect("pause" in GLYPHS).toBe(false);
  });

  it("renders the app-only glyphs", async () => {
    const { getByTestId } = await render(<Icon name="menu" testID="menu" />);
    expect(getByTestId("menu").props.name).toBe("menu");
  });
});
