import { render, screen } from "@testing-library/react-native";

import { MathDraftPreview } from "@/features/chat/components/MathDraftPreview";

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
