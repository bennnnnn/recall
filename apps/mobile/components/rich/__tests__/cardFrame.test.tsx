/** Every card in a chat has one frame, and is white (`surface`; owner, 2026-12-25). */
import { cardFrame } from "@/components/rich/cardFrame";
import { readSource, ROOT } from "@/lib/__tests__/support/sourceFiles";
import { darkTheme, lightTheme } from "@/lib/theme/colors";

const FRAMED = [
  "rich/ArrayBlock", "rich/CardShell", "rich/ClarifyCard", "rich/ComparisonBlock", "rich/KeyValueBlock",
  "rich/QuizCard", "rich/TeachingCard", "rich/VisualCard", "markdown/CodeBlock",
];
/** What is drawn inside a card, or has a border of its own. */
const FILLED = [
  "rich/AnswerBlock", "rich/ChartBlock", "rich/ChemistryBlock", "rich/MermaidBlock", "rich/Molecule3DBlock",
  "rich/QuoteBlock", "rich/StepFlow",
];
const source = (name: string) => readSource(`${ROOT}/components/${name}.tsx`);

it("fills a card with white, or the raised grey in dark", () => {
  expect(cardFrame(lightTheme).backgroundColor).toBe("#FFFFFF");
  expect(cardFrame(darkTheme).backgroundColor).toBe(darkTheme.surface);
});

it.each(FRAMED)("%s uses the one frame", (name) => {
  expect(source(name)).toContain("...cardFrame(");
});

it.each([...FRAMED, ...FILLED])("%s never takes the page's colour", (name) => {
  expect(source(name)).not.toMatch(/\b(t|theme)\.bg\b/);
});
