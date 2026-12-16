/**
 * A worked reply a model wrote itself, drawn as the server's (the textbook run, 2026-11-13).
 * Written with single line breaks ("$3x - 5 < 2x + 4$" then "**Required**"), its sections
 * ran into one paragraph: "3x − 5 < 2x + 4 **Required** Solve for x. **Solution**" and
 * "A = 2B + Ph **Substitution**". Each heading now starts its own section, settled and while
 * it streams, and a bold label in a sentence stays on its line.
 */
import { cleanup, render, within } from "@testing-library/react-native";
import { StyleSheet } from "react-native";

import { MarkdownContent } from "@/components/markdown/MarkdownContent";
import { WORK_INDENT } from "@/components/markdown/markdownContentStyles";
import {
  preprocessMarkdownForStream,
  type StreamingPreprocessCache,
} from "@/lib/markdown/preprocessStream";

jest.mock("expo-web-browser", () => ({ openBrowserAsync: jest.fn() }));
jest.mock("@/components/markdown/LinkPreviewCard", () => ({ LinkPreviewCard: () => null }));

/** The text a reader sees, the pieces in order. */
function seen(node: unknown): string {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(seen).join("");
  return ((node as { children?: unknown[] }).children ?? []).map(seen).join("");
}

// The saved b12 and b27 replies (GPT-6 Luna, 2026-11-13), and look-alikes a model writes:
// a section title with words after it, a part, a numbered move with ")".
const INEQUALITY = [
  "### Solve the inequality",
  "**Given**  ",
  "$3x - 5 < 2x + 4$",
  "**Required**  ",
  "Solve for $x$.",
  "**Solution**",
  "",
  "**1. Subtract $2x$ from both sides** — Subtraction property of inequality",
  "$x - 5 < 4$",
  "**2. Add $5$ to both sides** — Addition property of inequality",
  "$x < 9$",
].join("\n");
const PRISM = [
  "**Given**  ",
  "Prism altitude: $15\\ \\text{cm}$  ",
  "Base area: $24\\ \\text{cm}^2$  ",
  "**Required**  ",
  "Total surface area",
  "**Solution**  ",
  "",
  "**Total surface area formula**  ",
  "$A = 2B + Ph$",
  "**Substitution**  ",
  "$A = 2(24) + 24(15)$",
  "$A = 48 + 360$",
  "**Answer**  ",
  "$\\boxed{408\\ \\text{cm}^2}$",
].join("\n");
const UNNAMED = "**Given**  \n$m = 2$\n\n**Required**  \n$x$\n\n**Solution**  \n$m g h = \\frac{1}{2} k x^2$";
// A heading that starts lowercase is a heading too (review, 2026-11-13: "pH = 3 pOH from pH").
const LOWERCASE = [
  "**Given**  ",
  "$pH = 3$",
  "**pOH from pH**",
  "$pOH = 14 - pH$",
  "**de Broglie relation**",
  String.raw`$\lambda = \frac{h}{p}$`,
  "**x-intercept**",
  "$x = 3$",
].join("\n");
const TITLES = [
  "**Given**  ",
  "$m = 2\\,\\mathrm{kg}$, $a = 3\\,\\mathrm{m/s^2}$",
  "**Required:** the force $F$",
  "**(a) Force on the cart**",
  "$F = m a$",
  "**Answer (a)**  ",
  "$F = 6\\,\\mathrm{N}$",
].join("\n");

async function headings(content: string, streaming: boolean): Promise<string[]> {
  const screen = await render(<MarkdownContent content={content} streaming={streaming} />);
  const found = [
    ...screen.queryAllByTestId("workout-heading"),
    ...screen.queryAllByTestId("workout-subheading"),
    ...screen.queryAllByTestId("lesson-step-label"),
    ...screen.queryAllByTestId("workout-part-title"),
  ].map((node) => seen(node.children).trim());
  // No heading's word is left inside a line of working.
  const lines = screen.queryAllByTestId("workout-line").map((node) => seen(node.children));
  expect(lines.filter((line) => /Required|Solution|Substitution|Answer/.test(line))).toEqual([]);
  await cleanup();
  return found;
}

describe("a worked reply written with single line breaks", () => {
  it.each([false, true])("starts each section on its own line (streaming: %s)", async (streaming) => {
    expect(await headings(INEQUALITY, streaming)).toEqual(
      expect.arrayContaining(["Given", "Required", "Solution", "Subtract 2x from both sides", "Add 5 to both sides"]),
    );
    expect(await headings(PRISM, streaming)).toEqual(
      expect.arrayContaining(["Given", "Required", "Solution", "Total surface area formula", "Substitution", "Answer"]),
    );
  });

  // The owner, 2026-12-15: **Solution** sits on a faint label (the accent's light tint, no
  // border), so it reads as the title of its steps; nothing else of the layout gets one.
  it.each([
    ["named formula", PRISM, false], ["named formula", PRISM, true],
    ["unnamed formula", UNNAMED, false], ["unnamed formula", UNNAMED, true],
  ] as const)("puts Solution on its faint label above a %s (case %#)", async (_name, content, streaming) => {
    const screen = await render(<MarkdownContent content={content} streaming={streaming} />);
    const labels = screen.queryAllByTestId("workout-solution-label");
    expect(labels).toHaveLength(1);
    expect(seen(labels[0]!.children).trim()).toBe("Solution");
    const style = Object.assign({}, ...[labels[0]!.props.style].flat());
    expect(style.backgroundColor).toBeTruthy();
    expect(style.borderWidth ?? 0).toBe(0);
    await cleanup();
  });

  it("keeps Solution's label as its unnamed formula starts streaming", async () => {
    const prefix = UNNAMED.slice(0, UNNAMED.indexOf("$m g h"));
    const screen = await render(<MarkdownContent content={prefix} streaming />);
    const labelStyle = StyleSheet.flatten(screen.getByTestId("workout-solution-label").props.style);
    expect(within(screen.getByTestId("workout-solution-label")).getByTestId("stream-caret", { includeHiddenElements: true })).toBeOnTheScreen();
    for (const tail of ["$m", "$m g h =", "$m g h = \\frac{1}{2} k x^2$"]) {
      await screen.rerender(<MarkdownContent content={prefix + tail} streaming />);
      expect(screen.getAllByTestId("workout-solution-label")).toHaveLength(1);
      expect(StyleSheet.flatten(screen.getByTestId("workout-solution-label").props.style)).toEqual(labelStyle);
    }
    await screen.rerender(<MarkdownContent content={UNNAMED} />);
    const section = screen.getAllByTestId("workout-section").find((node) => seen(node).startsWith("Solution"))!;
    const body = StyleSheet.flatten(within(section).getByTestId("workout-body").props.style);
    expect(body.paddingLeft).toBe(WORK_INDENT);
    expect(body.borderLeftWidth ?? 0).toBe(0);
    expect(StyleSheet.flatten(screen.getByTestId("workout-solution-label").props.style)).toEqual(labelStyle);
  });

  // Streaming, every frame keeps them off the row above (below).
  it("heads a section with a lowercase title", async () => {
    expect(await headings(LOWERCASE, false)).toEqual(
      expect.arrayContaining(["pOH from pH", "de Broglie relation", "x-intercept"]),
    );
  });

  it("keeps each line of working its own row", async () => {
    const screen = await render(<MarkdownContent content={PRISM} />);
    const substitution = screen.getAllByTestId("workout-section").find((node) =>
      seen(node.children).startsWith("Substitution"),
    )!;
    expect(within(substitution).getAllByTestId("workout-line")).toHaveLength(2);
    await cleanup();
  });

  it("starts a section title with words after it and a part on their own lines", async () => {
    const screen = await render(<MarkdownContent content={TITLES} />);
    const given = seen(screen.getAllByTestId("workout-section")[0]!.children);
    expect(given).toMatch(/^Given/);
    expect(given).not.toMatch(/Required/);
    expect(screen.getByTestId("workout-part")).toBeOnTheScreen();
    expect(screen.getByTestId("workout-answer")).toHaveTextContent(/F = 6/);
    await cleanup();
  });

  it("leaves a bold label in a sentence and an unworked reply as written", async () => {
    const label = "**Given**  \n$m = 5\\,\\mathrm{kg}$  \n**Speed:** $3\\,\\mathrm{m/s}$";
    const screen = await render(<MarkdownContent content={label} />);
    expect(seen(screen.toJSON())).toMatch(/Speed:/);
    expect(screen.queryAllByTestId("workout-subheading")).toHaveLength(0);
    await cleanup();
    const plan = await render(<MarkdownContent content={"Here is the plan:\n**Step 1** boil the water."} />);
    expect(seen(plan.toJSON())).toMatch(/Here is the plan: Step 1 boil the water\./);
    await cleanup();
  });
});

describe("a worked reply's heading while it streams", () => {
  const HEADING =
    /^\*\*(?:Given|Required|Solution|Substitution|Answer|\d+\. [^*]+|[A-Z][a-z]+ [a-z ]+formula|pOH from pH|de Broglie relation|x-intercept)\*\*/;

  // The tail's first line had no line above it inside the tail: "**Required**", typed out,
  // sat on the row above until its line ended (14 of 89 frames for b12, review 2026-11-13).
  it.each([INEQUALITY, PRISM, TITLES, LOWERCASE])("never sits on the row above, at any frame: %#", (reply) => {
    let cache: StreamingPreprocessCache | null = null;
    const glued: string[] = [];
    for (let end = 1; end <= reply.length; end += 3) {
      const streamed = preprocessMarkdownForStream(reply.slice(0, end), cache);
      cache = streamed.cache;
      const lines = streamed.prepared.split("\n");
      lines.forEach((line, index) => {
        const above = lines[index - 1] ?? "";
        // A "###" line is a block of its own: nothing runs into it.
        const block = above.startsWith("**") || /^#{1,6}\s/.test(above);
        if (index > 0 && HEADING.test(line) && above.trim() && !block) {
          glued.push(`${above} / ${line}`);
        }
      });
    }
    expect(glued).toEqual([]);
  });
});

// "Un coche acelera de 0 a 25 m/s en 5 s. ¿Cuál es su aceleración?" was worked in English
// (live, 2026-11-15); the API now writes the layout's headings in the reply's language once
// the reply ends (it streams with the English ones), and the card's heading in it too.
const CARD = "```answer\nverified: false\na = 5\\,\\mathrm{m/s^2}\n```";
const SPANISH = [
  "**Datos**  ",
  "$v_0 = 0\\,\\mathrm{m/s}$  ",
  "$v = 25\\,\\mathrm{m/s}$  ",
  "$t = 5\\,\\mathrm{s}$  ",
  "donde $v_0$ = velocidad inicial, $v$ = velocidad final, $t$ = tiempo",
  "",
  "**Incógnita**  ",
  "$a$ (aceleración)",
  "",
  "**Solución**",
  "",
  "**Aceleración**  ",
  "$a = \\frac{v - v_0}{t}$",
  "",
  "**Sustitución**  ",
  "$a = \\frac{25 - 0}{5}$  ",
  "$a = 5\\,\\mathrm{m/s^2}$",
  "",
  "**Respuesta**",
  "",
  CARD,
].join("\n");
const SPANISH_PARTS = [
  "**Datos**  ",
  "$m = 2\\,\\mathrm{kg}$  ",
  "",
  "**Solución**",
  "",
  "**(a) Fuerza**",
  "$F = m a$",
  "",
  "**Respuesta (a)**",
  "",
  CARD,
].join("\n");

describe("a worked reply in another language", () => {
  it("is laid out by its own headings, the Answer heading folded into the card", async () => {
    expect(await headings(SPANISH, false)).toEqual(
      expect.arrayContaining(["Datos", "Incógnita", "Solución", "Aceleración", "Sustitución"]),
    );
    const screen = await render(<MarkdownContent content={SPANISH} />);
    expect(screen.getByTestId("answer-box")).toBeOnTheScreen();
    expect(screen.getAllByTestId("answer-label")).toHaveLength(1);
    expect(seen(screen.toJSON())).not.toMatch(/Respuesta/);
    await cleanup();
  });

  it("keeps a part's letter on its card", async () => {
    const screen = await render(<MarkdownContent content={SPANISH_PARTS} />);
    expect(screen.getByTestId("workout-part")).toBeOnTheScreen();
    expect(seen(screen.toJSON())).not.toMatch(/Respuesta/);
    // The card carries the part's letter: its part label ("Answer (a)" in the app's language).
    expect(seen(screen.getByTestId("answer-label"))).toMatch(/answer_part_label|\(a\)/);
    await cleanup();
  });
});
