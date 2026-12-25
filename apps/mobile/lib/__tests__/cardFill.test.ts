/** Every card in a chat is white (`surface`; owner, 2026-12-25): none takes the page's colour. */
import { readSource, ROOT } from "@/lib/__tests__/support/sourceFiles";

const CARDS = [
  "rich/ArrayBlock", "rich/CardShell", "rich/ClarifyCard", "rich/ComparisonBlock", "rich/KeyValueBlock",
  "rich/QuizCard", "rich/QuoteBlock", "rich/TeachingCard", "rich/VisualCard", "rich/StepFlow",
  "rich/ChartBlock", "rich/MermaidBlock", "rich/ChemistryBlock", "rich/Molecule3DBlock", "rich/AnswerBlock",
  "markdown/CodeBlock",
];

it.each(CARDS)("%s is filled with the card colour", (name) => {
  const source = readSource(`${ROOT}/components/${name}.tsx`);
  expect(source).toMatch(/backgroundColor: (t|theme)\.surface,/);
  expect(source).not.toMatch(/\b(t|theme)\.bg\b/);
});
