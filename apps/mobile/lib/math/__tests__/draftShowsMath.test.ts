import { draftShowsMathPreview } from "@/lib/math/keyboard/draftText";

it.each([
  ["A shirt costs $25 and a pair of jeans costs $40. What is the total?", false],
  ["Solve $\\begin{cases}{x+y=5}\\\\{x-y=1}\\end{cases}$", true],
  ["Solve these equations together: $\\begin{cases}{x+y=5}\\\\{x-y=1}\\end{cases}$", true],
  ["Find x and y from these two equations $\\begin{cases}{x}\\\\{}\\end{cases}$", true],
  ["$\\frac{\\partial}{\\partial x}\\nabla\\sin\\cos\\tan\\log\\ln$", true],
])("%s: drawn as maths %s", (draft, drawn) => {
  expect(draftShowsMathPreview(draft)).toBe(drawn);
});
