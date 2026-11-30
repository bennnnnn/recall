import { render } from "@testing-library/react-native";

import { Icon, lineAsPathData } from "@/ui/icons/Icon";

it("draws a glyph's straight line as a path, end to end", () => {
  expect(lineAsPathData({ x1: "8.59", y1: "13.51", x2: "15.42", y2: "17.49" })).toBe("M8.59 13.51L15.42 17.49");
});

it("draws share's two connecting lines, not three loose dots", async () => {
  const ui = await render(<Icon name="share" />);
  const root = ui.root;
  if (!root) throw new Error("nothing drawn");
  const strokes = root.queryAll((node) => typeof node.props.d === "string" && /^M[\d.]+ [\d.]+L/.test(node.props.d));
  expect(strokes.length).toBeGreaterThanOrEqual(2);
});
