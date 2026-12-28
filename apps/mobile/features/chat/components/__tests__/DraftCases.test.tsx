import { render, screen } from "@testing-library/react-native";

import { MathDraftPreview } from "@/features/chat/components/MathDraftPreview";
import { caretStepRight } from "@/lib/math/keyboard/caretStops";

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
