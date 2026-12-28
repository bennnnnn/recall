import { render, screen } from "@testing-library/react-native";
import { StyleSheet, Text } from "react-native";

import { DraftCases } from "@/features/chat/components/DraftCases";
import { MathDraftPreview } from "@/features/chat/components/MathDraftPreview";
import { InSentBubble, MathDraftSize } from "@/features/chat/components/mathDraftSize";
import { caretStepRight } from "@/lib/math/keyboard/caretStops";
import { spacedDraftMath } from "@/lib/math/keyboard/draftText";
import { parseSimpleLatex } from "@/lib/math/latexParse";
import { layoutMath } from "@/lib/math/layout";

const mockScreen = { width: 320, height: 568, scale: 2, fontScale: 1 };
jest.mock("react-native/Libraries/Utilities/useWindowDimensions", () => ({
  __esModule: true,
  default: () => mockScreen,
}));

const two = "\\begin{cases}{x+y=5}\\\\{x-y=1}\\end{cases}";
const hidden = { includeHiddenElements: true };

it.each([
  ["one set", `$${two}$`, 1],
  ["two sets side by side", `$${two}${two}$`, 2],
  ["a set inside a row", `$\\begin{cases}{${two}}\\\\{}\\end{cases}$`, 2],
  ["a set in a fraction", `$\\frac{${two}}{2}$`, 1],
])("draws %s, never its code", async (_name, input, braces) => {
  for (let caret = 0; caret <= input.length; caret += 1) {
    const view = await render(<MathDraftPreview input={input} caret={caret} />);
    expect({ caret, typed: screen.queryByTestId("math-draft-as-typed", hidden) }).toEqual({ caret, typed: null });
    expect(screen.getAllByTestId("math-cases-brace", hidden)).toHaveLength(braces);
    await view.unmount();
  }
});

it("shows the caret in whichever row it stands", async () => {
  const input = `$${two}$`;
  for (const [row, typed] of ["x+y=5", "x-y=1"].entries()) {
    const view = await render(<MathDraftPreview input={input} caret={input.indexOf(typed) + typed.length} />);
    expect(screen.getByTestId(new RegExp(`^math-slot-row-${row + 1}-caret`), hidden)).toBeTruthy();
    await view.unmount();
  }
});

it.each([
  "$\\begin{cases}{x=\\frac{1}{2}}\\\\{y=2}\\end{cases}$",
  "$\\begin{cases}{\\frac{x}{2}+y=4}\\\\{x-y=\\sqrt{4}}\\end{cases}$",
  "$\\frac{\\sqrt{2}}{x+\\frac{1}{3}}$",
  "$\\sqrt{\\frac{1}{2}}+1$",
  "$\\begin{cases}{\\frac{x}{2}\\frac{y}{3}=1}\\\\{x=1}\\end{cases}$",
  "$\\frac{x}{2}\\sqrt{3}\\frac{y}{3}$",
  "$\\sqrt{x^{2}\\frac{1}{3}}$",
])("draws one caret at every stop of %s", async (input) => {
  const seen = new Set<number>();
  for (let caret = 1; !seen.has(caret); caret = caretStepRight(input, caret)) {
    seen.add(caret);
    const view = await render(<MathDraftPreview input={input} caret={caret} />);
    expect({ caret, drawn: screen.queryAllByTestId(/caret/, hidden).length }).toEqual({ caret, drawn: 1 });
    await view.unmount();
  }
  expect(seen.size).toBeGreaterThan(5);
});

it.each([
  ["x+y=5", 28, 1],
  ["123x+456y+789z=1234", 28, 1],
  ["123x+456y+789z=1234", 16, 1],
  ["123456x+456789y+789123z=123456789", 28, 1],
  // A phone set to large text, where the row's end was out of reach (review of #3284).
  ["123x+456y+789z+123x+456y+789z=1234", 28, 1.5],
  ["x+y+x+y+x+y+x+y=10", 28, 1],
])("fits the row %s on a small phone at size %d, text at %d", async (row, size, fontScale) => {
  mockScreen.fontScale = fontScale;
  await render(
    <MathDraftSize.Provider value={{ base: size, size }}>
      <DraftCases color="black" rows={["y=2", row]}>
        <MathDraftSize.Consumer>{(at) => <Text testID="size">{at.size}</Text>}</MathDraftSize.Consumer>
      </DraftCases>
    </MathDraftSize.Provider>,
  );
  mockScreen.fontScale = 1;
  const drawn = Number(screen.getByTestId("size").children[0]);
  const brace = drawn * 0.6;
  expect(drawn).toBeLessThanOrEqual(size);
  expect(fontScale * layoutMath(parseSimpleLatex(spacedDraftMath(row)), drawn).width + brace + 6).toBeLessThanOrEqual(320 - 82 + 0.01);
  expect(drawn * fontScale).toBeGreaterThanOrEqual(8);
});

it.each([
  ["x+y+x+y+x+y+x+y=10", 1],
  ["123x+456y+789z=1234", 1.5],
])("fits the row %s in a sent bubble on a small phone, text at %d", async (row, fontScale) => {
  mockScreen.fontScale = fontScale;
  await render(
    <InSentBubble.Provider value>
      <DraftCases color="black" rows={[row, "x-y=1"]}>
        <MathDraftSize.Consumer>{(at) => <Text testID="size">{at.size}</Text>}</MathDraftSize.Consumer>
      </DraftCases>
    </InSentBubble.Provider>,
  );
  mockScreen.fontScale = 1;
  const drawn = Number(screen.getByTestId("size").children[0]);
  const brace = drawn * 0.6;
  // 82% of the row between the screen's 16-point margins, less the bubble's own 12 each side.
  expect(brace + 6 + fontScale * layoutMath(parseSimpleLatex(spacedDraftMath(row)), drawn).width).toBeLessThanOrEqual(212.17);
  expect(drawn * fontScale).toBeGreaterThanOrEqual(8);
});

it("a sent message's rows are sized to its bubble, the composer's to the page", async () => {
  const input = "$\\begin{cases}{x+y+x+y+x+y+x+y=10}\\\\{x-y=1}\\end{cases}$";
  const braceOf = async (sent: boolean) => {
    const view = await render(<MathDraftPreview input={input} showCaret={false} sent={sent} />);
    const width = StyleSheet.flatten(screen.getByTestId("math-cases-brace", hidden).props.style).width as number;
    await view.unmount();
    return width;
  };
  expect(await braceOf(true)).toBeLessThan(await braceOf(false));
});
