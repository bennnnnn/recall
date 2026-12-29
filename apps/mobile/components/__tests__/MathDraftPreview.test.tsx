import { Dimensions, StyleSheet } from "react-native";
import { configure, fireEvent, render, within } from "@testing-library/react-native";

import { MathDraftPreview } from "@/features/chat/components/MathDraftPreview";
import { MathLiveAnswer } from "@/features/chat/components/MathLiveAnswer";
import { caretStepLeft } from "@/lib/math/keyboard/caretStops";
import * as draftNodes from "@/lib/math/keyboard/draftNodes";
import * as liveAnswer from "@/lib/math/live/answer";
import { MATH_NOT_GLYPH } from "@/lib/math/glyphs";
import { BODY_LINE_AT_16 } from "@/lib/math/layout";
import * as sentry from "@/lib/sentry";
import { sentMessageShowsMathPreview, spacedDraftMath, textRuns } from "@/lib/math/keyboard/draftText";
import { ACCENTS } from "@/lib/theme/accent";
import { lightTheme } from "@/lib/theme/colors";

jest.mock("@/lib/api", () => ({ api: { calculate: jest.fn() } }));

// These tests read the drawing. The composer's preview is hidden from screen readers (its
// text field reads the draft), so queries look inside hidden views unless a test says not to.
configure({ defaultIncludeHiddenElements: true });
const READER = { includeHiddenElements: false };

describe("sentMessageShowsMathPreview", () => {
  it("keeps a question around an equation as text", () => {
    expect(sentMessageShowsMathPreview("Why does $x^2 = 9$ have two solutions?")).toBe(false);
    expect(sentMessageShowsMathPreview("$x^2 = 9$")).toBe(true);
  });
});

// The keys type `\times ` with a space that ends the command and `+` with none, so the
// typed `3+1\times 2` drew "3+1× 2".
describe("spacedDraftMath", () => {
  it.each([
    [String.raw`3+1\times 2`, String.raw`3 + 1 \times 2`],
    [String.raw`a\le b`, String.raw`a \le b`],
    ["x=5", "x = 5"],
    ["-3+x", "-3 + x"],
    ["(-x)", "(-x)"],
    ["a, -b", "a, -b"],
    [String.raw`2\pi r`, String.raw`2\pi{}r`],
    [String.raw`\alpha+1`, String.raw`\alpha + 1`],
    [String.raw`\sin x`, String.raw`\sin x`],
    ["x^{n+1}", "x^{n+1}"],
    ["3+", String.raw`3 +\,`],
    // Words in a text group are text: `x-ray` stays one word.
    [String.raw`\text{x-ray}+1`, String.raw`\text{x-ray} + 1`],
    [String.raw`\mathrm{a=b}`, String.raw`\mathrm{a=b}`],
  ])("spaces %s as a reply would: %s", (draft, drawn) => {
    expect(spacedDraftMath(draft)).toBe(drawn);
  });

  it("spaces an operation after a fraction or root, and keeps a script's close", () => {
    expect(spacedDraftMath("+3", { termBefore: true })).toBe(String.raw`\,+ 3`);
    expect(spacedDraftMath("+3")).toBe("+3");
    expect(spacedDraftMath("n+1", { tight: true })).toBe("n+1");
  });
});

describe("MathDraftPreview for a screen reader", () => {
  it("leaves the composer's draft to its text field: no unnamed caret buttons", async () => {
    const { queryAllByRole, getByTestId } = await render(
      <MathDraftPreview input={String.raw`$\frac{1}{2}$ + $x_1^2$`} caret={0} onMoveCaret={jest.fn()} />,
    );
    expect(queryAllByRole("button", READER)).toHaveLength(0);
    expect(getByTestId("math-draft-preview").props.accessibilityElementsHidden).toBe(true);
  });

  it("reads a sent math message as one element, its maths in words", async () => {
    const { queryAllByRole, getByRole } = await render(
      <MathDraftPreview input={String.raw`Solve $\frac{1}{2}x = 3$`} sent showCaret={false} />,
    );
    expect(queryAllByRole("button", READER)).toHaveLength(0);
    expect(getByRole("text", { name: "Solve 1 over 2, x = 3", ...READER })).toBeOnTheScreen();
  });
});

describe("MathDraftPreview", () => {
  it("draws the keyboard's x^{2} as a reply draws x²: italic x, a smaller 2 against it", async () => {
    const { getByText, getByTestId } = await render(
      <MathDraftPreview input="$x^{2}$" sent showCaret={false} />,
    );
    expect(getByText("x")).toHaveStyle({ fontFamily: "KaTeX_MathItalic", fontSize: 16 });
    expect(getByText("2")).toHaveStyle({ fontSize: 11 });
    expect(getByTestId("math-slot-sup")).toHaveStyle({ minWidth: 0 });
  });

  it("draws the keypad's set and upright letters, never their command names", async () => {
    const { getAllByTestId, getByText, queryByText } = await render(
      <MathDraftPreview input={String.raw`$\mathbb{N}$ $\mathbb{R}$ $\mathrm{i}$`} sent showCaret={false} />,
    );
    expect(getAllByTestId("math-blackboard").map((letter) => letter.props.children)).toEqual(["N", "R"]);
    expect(getByText("i")).toBeOnTheScreen();
    expect(queryByText(/mathbb|mathrm/)).toBeNull();
  });

  it("reads a letter after an earlier $…$ as math too", async () => {
    const { getByText } = await render(
      <MathDraftPreview input={String.raw`$\sqrt{2}$ $x_{2}$`} sent showCaret={false} />,
    );
    expect(getByText("x")).toHaveStyle({ fontFamily: "KaTeX_MathItalic" });
  });

  it("raises a script inside a fraction onto its base", async () => {
    const { getAllByTestId } = await render(
      <MathDraftPreview input={String.raw`$\frac{d^{2}}{dx^{2}}$`} sent showCaret={false} />,
    );
    expect(getAllByTestId("math-script-stack")).toHaveLength(2);
  });

  it("keeps the text before an integral or a sum, not only the operator", async () => {
    const integral = await render(
      <MathDraftPreview input={String.raw`$\int $ $\int_{0}^{1}$`} sent showCaret={false} />,
    );
    expect(integral.getAllByText("∫")).toHaveLength(2);
    const sum = await render(<MathDraftPreview input={String.raw`$y=\sum_{n}^{3}$`} sent showCaret={false} />);
    expect(sum.getByText("y")).toBeOnTheScreen();
  });

  it("draws a row of calculus keys, which read as prose and drew an empty bubble", async () => {
    const row = String.raw`$\partial $ $\frac{\partial}{\partial x}$ $\nabla $ $\vec{2}$ $\cdot $ $\infty $`;
    const { getByTestId, getByText } = await render(<MathDraftPreview input={row} sent showCaret={false} />);
    expect(getByTestId("math-draft-preview")).toBeOnTheScreen();
    expect(getByText("∇")).toBeOnTheScreen();
  });

  it.each([String.raw`$\ln\left(x^{2}+1\right)$`, String.raw`$\left[x+1\right]^{2}$`])(
    "draws a sized bracket as the bracket, never the word: %s",
    async (input) => {
      // A pasted `\ln\left(x^{2}+1\right)` drew "lnleft(x² + 1)".
      const { queryByText, getByTestId } = await render(
        <MathDraftPreview input={input} sent showCaret={false} />,
      );
      expect(queryByText(/left|right/)).toBeNull();
      expect(getByTestId("math-draft-preview")).toHaveTextContent(/[([]x/);
    },
  );

  it("gives a sent bubble no caret targets, which wrapped to an empty line", async () => {
    const sent = await render(<MathDraftPreview input="$x y 7$" sent showCaret={false} />);
    expect(sent.queryByTestId("math-slot-before")).toBeNull();
    expect(sent.queryByTestId("math-slot-after")).toBeNull();
    const composer = await render(<MathDraftPreview input="$x y 7$" caret={2} />);
    expect(composer.getByTestId("math-slot-after")).toBeOnTheScreen();
  });

  it("shrinks every script, a definite integral's limits included", async () => {
    const { getByText } = await render(
      <MathDraftPreview input={String.raw`$\int_{0}^{1}$`} showCaret={false} />,
    );
    expect(getByText("0")).toHaveStyle({ fontSize: 11 });
    expect(getByText("1")).toHaveStyle({ fontSize: 11 });
  });

  it("keeps words outside the dollars as upright text", async () => {
    const { getByText } = await render(<MathDraftPreview input="solve $x$" showCaret={false} />);
    expect(getByText(/solve/)).not.toHaveStyle({ fontFamily: "KaTeX_MathItalic" });
  });

  it("uses readable root degree text while preserving the full-size radicand", async () => {
    const { getByText, getByTestId } = await render(
      <MathDraftPreview input={String.raw`$\sqrt[6]{9}$`} showCaret={false} />,
    );
    expect(getByTestId("math-slot-nroot-index")).toBeOnTheScreen();
    expect(getByText("6")).toHaveStyle({ fontSize: 12, lineHeight: 15 });
    expect(getByText("9")).toHaveStyle({ fontSize: 16, lineHeight: 20 });
  });

  it("paints a dropped command slash as a fraction", async () => {
    const { getByTestId, queryByText } = await render(
      <MathDraftPreview input="$frac{d^{2}}{dx^{2}}$" showCaret={false} />,
    );
    expect(getByTestId("math-frac")).toBeOnTheScreen();
    expect(queryByText(/frac\{/)).toBeNull();
  });

  it("marks the box being filled in a darker grey than one still waiting, and none that is filled", async () => {
    const dark = { backgroundColor: lightTheme.borderStrong };
    const grey = { backgroundColor: lightTheme.control };
    const empty = await render(<MathDraftPreview input={String.raw`$\frac{}{}$`} caret={7} />);
    expect(empty.getByTestId("math-slot-num-active")).toHaveStyle(dark);
    expect(empty.getByTestId("math-slot-den-placeholder")).toHaveStyle(grey);
    expect(empty.getByTestId("math-slot-num-caret")).toHaveStyle({ backgroundColor: ACCENTS.green.light.primary });

    const filled = await render(<MathDraftPreview input={String.raw`$\frac{8}{}$`} caret={10} />);
    expect(filled.queryByTestId("math-slot-num-active")).toBeNull();
    expect(filled.queryByTestId("math-slot-num-placeholder")).toBeNull();
    expect(filled.getByTestId("math-slot-den-active")).toHaveStyle(dark);
  });

  // The owner, 2026-12-29: a 7 typed over a fraction's bar pushed the bar down, and the 8 under it back up.
  it("gives an empty box the height of the line typed in it", async () => {
    const { getByTestId } = await render(<MathDraftPreview input={String.raw`$\frac{}{}$`} caret={7} size={32} />);
    const line = 2 * BODY_LINE_AT_16 * Dimensions.get("window").fontScale;
    expect(getByTestId("math-slot-num")).toHaveStyle({ minHeight: line });
    expect(getByTestId("math-slot-den")).toHaveStyle({ minHeight: line });
  });

  it.each([["sum", "Σ"], ["prod", "Π"]])("draws \\%s upright and large, never as a slanted letter", async (name, sign) => {
    const { getByTestId } = await render(<MathDraftPreview input={`$3+\\${name}_{n=1}^{5}n$`} caret={2} />);
    expect(getByTestId("math-big-sign")).toHaveTextContent(sign);
    expect(getByTestId("math-big-sign")).toHaveStyle({ fontSize: 32, lineHeight: 36 });
  });

  it("draws a definite integral with a lower limit and an upper limit", async () => {
    const { getByTestId } = await render(
      <MathDraftPreview input={String.raw`$\int_{}^{}$`} showCaret={false} />,
    );
    expect(getByTestId("math-integral-sign")).toHaveStyle({ fontSize: 32, lineHeight: 36 });
    expect(getByTestId("math-integral-limits")).toHaveStyle({ minHeight: 36, marginHorizontal: 4 });
    expect(getByTestId("math-slot-sub-placeholder")).toHaveStyle({ backgroundColor: lightTheme.control });
    expect(getByTestId("math-slot-sup-placeholder")).toHaveStyle({ backgroundColor: lightTheme.control });
  });
});

describe("MathDraftPreview operator spacing", () => {
  type Node = { children: (Node | string)[] | null };
  const drawn = (node: Node | string): string =>
    typeof node === "string" ? node : (node.children ?? []).map(drawn).join("");

  it("spaces every operation evenly, whichever key typed it", async () => {
    const view = await render(<MathDraftPreview input={String.raw`3+1\times 2`} caret={0} />);
    expect(drawn(view.toJSON() as Node).replace(/\u00a0/g, " ")).toBe("3 + 1 × 2");
  });

  it("spaces an operation that follows a fraction", async () => {
    const view = await render(<MathDraftPreview input={String.raw`$\frac{1}{2}+3$`} caret={0} />);
    expect(drawn(view.toJSON() as Node).replace(/\u00a0/g, " ")).toBe("12 + 3");
  });
});

describe("MathDraftPreview: one piece per draft node", () => {
  const press = (locationX: number) => ({ nativeEvent: { locationX } });

  it("draws plain text in the math face and a command run as math", async () => {
    const plain = await render(<MathDraftPreview input="$x+1$" showCaret={false} />);
    // Spaced as a reply is: the renderer draws each space as a no-break one.
    expect(plain.getByText(/^\s?\+\s1$/)).toHaveStyle({ fontSize: 16 });
    const command = await render(<MathDraftPreview input={String.raw`$\pi r$`} showCaret={false} />);
    expect(command.queryByText(String.raw`\pi r`)).toBeNull();
    expect(command.getByTestId("math-slot-text")).toBeOnTheScreen();
  });

  it("moves the caret to a text run's near or far end by where it is tapped", async () => {
    const onMoveCaret = jest.fn();
    const { getByTestId } = await render(
      <MathDraftPreview input="$ab$" showCaret={false} onMoveCaret={onMoveCaret} />,
    );
    await fireEvent.press(getByTestId("math-slot-text"), press(2));
    await fireEvent.press(getByTestId("math-slot-text"), press(30));
    expect(onMoveCaret.mock.calls).toEqual([[1], [3]]);
  });

  it("shows a text run's caret at its start or its end", async () => {
    const inside = await render(<MathDraftPreview input={String.raw`$x+\frac{1}{2}$`} caret={7} />);
    expect(inside.queryByTestId("math-slot-text-caret")).toBeNull();
    expect(inside.queryByTestId("math-slot-text-caret-start")).toBeNull();
    const end = await render(<MathDraftPreview input={String.raw`$x+\frac{1}{2}$`} caret={3} />);
    expect(end.getByTestId("math-slot-text-caret")).toBeOnTheScreen();
    const after = await render(<MathDraftPreview input={String.raw`$\frac{1}{2}+x$`} caret={12} />);
    expect(after.getByTestId("math-slot-text-caret-start")).toBeOnTheScreen();
  });

  it("shows the caret between two digits, in the line and in a box, and moves no digit for it", async () => {
    const line = await render(<MathDraftPreview input="$1234$" caret={3} />);
    // One piece: a number wraps whole, wherever the caret stands in it.
    expect(line.getAllByTestId("math-slot-text")).toHaveLength(1);
    expect(line.getByText("12")).toBeTruthy();
    expect(line.getByText("34")).toBeTruthy();
    expect(line.getAllByTestId(/caret/)).toHaveLength(1);
    expect(line.getByTestId("math-slot-text-caret")).toHaveStyle({ width: 2, marginHorizontal: -1 });
    const box = await render(<MathDraftPreview input={String.raw`$\frac{123}{4}$`} caret={8} />);
    expect(box.getByText("1")).toBeTruthy();
    expect(box.getByText("23")).toBeTruthy();
    expect(box.getByTestId("math-slot-num-caret-inside")).toBeOnTheScreen();
    expect(box.getAllByTestId(/caret/)).toHaveLength(1);
  });

  it("puts the caret at the digit tapped", async () => {
    const onMoveCaret = jest.fn();
    const { getByTestId } = await render(<MathDraftPreview input="$1234$" showCaret={false} onMoveCaret={onMoveCaret} />);
    await fireEvent(getByTestId("math-slot-text"), "layout", { nativeEvent: { layout: { width: 80 } } });
    for (const x of [3, 22, 41, 78]) await fireEvent.press(getByTestId("math-slot-text"), press(x));
    expect(onMoveCaret.mock.calls).toEqual([[1], [2], [3], [5]]);
  });

  it("puts the caret in the formula tapped when two stand side by side", async () => {
    const onMoveCaret = jest.fn();
    const { getByTestId } = await render(<MathDraftPreview input="$x$ $y$" showCaret={false} onMoveCaret={onMoveCaret} />);
    await fireEvent(getByTestId("math-slot-text"), "layout", { nativeEvent: { layout: { width: 40 } } });
    for (const x of [1, 14, 26, 39]) await fireEvent.press(getByTestId("math-slot-text"), press(x));
    expect(onMoveCaret.mock.calls).toEqual([[1], [2], [5], [6]]);
  });

  it("puts the caret at the digit tapped in a box, and at a drawn box's nearer end", async () => {
    const onMoveCaret = jest.fn();
    const { getByTestId } = await render(
      <MathDraftPreview input={String.raw`$\frac{123}{4^{2}}$`} showCaret={false} onMoveCaret={onMoveCaret} />,
    );
    await fireEvent(getByTestId("math-slot-num"), "layout", { nativeEvent: { layout: { width: 60 } } });
    await fireEvent.press(getByTestId("math-slot-num"), press(21));
    await fireEvent(getByTestId("math-slot-den"), "layout", { nativeEvent: { layout: { width: 60 } } });
    await fireEvent.press(getByTestId("math-slot-den"), press(21));
    expect(onMoveCaret.mock.calls).toEqual([[8], [12]]);
  });

  it.each([
    [String.raw`$a\not\in B$`, "a ∉ B"],
    [String.raw`$a\not= b$`, "a ≠ b"],
    [String.raw`$a\not\leq b$`, "a ≰ b"],
  ])("keeps %s negated where the line may wrap, in a sent bubble too", async (input, drawn) => {
    type Node = { children: (Node | string)[] };
    const text = (node: Node | string): string => (typeof node === "string" ? node : (node.children ?? []).map(text).join(""));
    const { getByTestId } = await render(<MathDraftPreview input={input} showCaret={false} sent />);
    const seen = text(getByTestId("math-draft-preview", { includeHiddenElements: true }) as unknown as Node);
    expect(seen.replaceAll(`${MATH_NOT_GLYPH}=`, "≠").replaceAll(`${MATH_NOT_GLYPH}∈`, "∉").replace(/\s+/g, " ").trim()).toBe(drawn);
  });

  it("draws a big sign inside a script at the script's size", async () => {
    const size = async (input: string) => {
      const view = await render(<MathDraftPreview input={input} size={28} />);
      return StyleSheet.flatten(view.getByTestId("math-big-sign", { includeHiddenElements: true }).props.style).fontSize as number;
    };
    expect(await size(String.raw`$x^{\sum_{n=1}^{5}n}$`)).toBeLessThan(0.8 * (await size(String.raw`$\sum_{n=1}^{5}n$`)));
  });

  it("moves a root's sign right of a degree wider than one figure", async () => {
    const { getByTestId } = await render(<MathDraftPreview input={String.raw`$\sqrt[n^{2}]{x}$`} size={28} />);
    const left = () => StyleSheet.flatten(getByTestId("math-sqrt-radicand").props.style).left as number;
    const before = left();
    await fireEvent(getByTestId("math-sqrt-degree"), "layout", { nativeEvent: { layout: { width: 34, height: 21 } } });
    expect(before).toBeLessThan(34);
    expect(left()).toBeGreaterThan(34);
  });

  it("draws a root's degree small, a power in it too", async () => {
    const { getByText } = await render(<MathDraftPreview input={String.raw`$\sqrt[n^{2}]{x}$`} size={28} />);
    const size = (text: string) => StyleSheet.flatten(getByText(text, { includeHiddenElements: true }).props.style).fontSize as number;
    expect(size("n")).toBeLessThan(28);
    expect(size("2")).toBeLessThan(size("n"));
  });

  it.each([["$\\bar{x^{2}}$"], ["$\\hat{x_{1}}+3$"], ["$\\mathbf{v^{2}}$"], ["$\\mathscr{x^{2}}$"], ["$\\mathtt{x^{2}}$"], ["$\\bm{x^{2}}$"]])("draws %s whole under its accent or font", (pasted) => {
    const command = pasted.slice(1, pasted.indexOf("{"));
    const holder = draftNodes.findDraftNodes(pasted).find((node) => pasted.slice(node.start, node.end).includes(command));
    expect(holder?.kind).toBe("text");
    expect(textRuns(pasted, holder!.start, holder!.end)[0]?.text).toMatch(/\{[a-z][\^_]\{\d\}\}/);
  });

  it.each(["dfrac", "tfrac"])("draws \\%s as a fraction, its power in the numerator", async (name) => {
    const { getByTestId } = await render(<MathDraftPreview input={`$\\${name}{x^{2}}{3}$`} />);
    expect(within(getByTestId("math-frac")).getByText("x", { includeHiddenElements: true })).toBeTruthy();
    expect(within(getByTestId("math-frac")).getByTestId("math-slot-sup")).toBeTruthy();
  });

  it("draws a vector's arrow inside a script at the script's size", async () => {
    const arrow = async (input: string) => {
      const view = await render(<MathDraftPreview input={input} size={28} />);
      const { fontSize, lineHeight } = StyleSheet.flatten(view.getByText("→", { includeHiddenElements: true }).props.style);
      return [fontSize as number, lineHeight as number];
    };
    const [top, nested] = [await arrow(String.raw`$\vec{z}$`), await arrow(String.raw`$x^{y^{\vec{z}}}$`)];
    expect(nested[0]).toBeLessThan(0.8 * top[0]);
    expect(nested[1]).toBeLessThan(0.8 * top[1]);
  });

  it.each([["$x^2$", "2"], ["$x_1$", "1"]])("keeps the script of %s small wherever the caret stops", async (input, script) => {
    expect([caretStepLeft(input, 4), caretStepLeft(input, 2)]).toEqual([2, 1]);
    for (const at of [4, 2, 1]) {
      const { getByText } = await render(<MathDraftPreview input={input} caret={at} size={28} />);
      expect(StyleSheet.flatten(getByText(script, { includeHiddenElements: true }).props.style).fontSize).toBeLessThan(28);
    }
  });

  it("puts no caret between two formulas, where a key would open a third", async () => {
    const onMoveCaret = jest.fn();
    const { getByTestId } = await render(<MathDraftPreview input="$x$ $y$" showCaret={false} onMoveCaret={onMoveCaret} />);
    await fireEvent(getByTestId("math-slot-text"), "layout", { nativeEvent: { layout: { width: 60 } } });
    for (const x of [1, 20, 30, 40, 59]) await fireEvent.press(getByTestId("math-slot-text"), press(x));
    expect(onMoveCaret.mock.calls).toEqual([[1], [2], [5], [5], [6]]);
  });

  it.each([
    ["$x=-3$", 3, "x = −3"],
    [String.raw`$3\times -5$`, 9, "3 × −5"],
    ["$x-3$", 2, "x − 3"],
    ["$3$ $+4$", 5, "3 +4"],
    [String.raw`$3+\lim_{x\to 0}x$`, 3, "3 + limx→0x"],
  ])("draws %s the same with the caret before its sign", async (input, caret, drawn) => {
    type Node = { children: (Node | string)[] };
    const text = (node: Node | string): string => (typeof node === "string" ? node : (node.children ?? []).map(text).join(""));
    const { getByTestId, getAllByTestId } = await render(<MathDraftPreview input={input} caret={caret} />);
    expect(text(getByTestId("math-draft-preview", { includeHiddenElements: true }) as unknown as Node).replace(/\s+/g, " ").trim()).toBe(drawn);
    expect(getAllByTestId(/-caret/, { includeHiddenElements: true })).toHaveLength(1);
  });

  it.each([
    [String.raw`$\frac{1}{2}\sum_{n=1}^{5}n$`, "math-big-sign"],
    [String.raw`$\frac{1}{2}\int_{0}^{1}x$`, "math-integral-sign"],
  ])("shows the caret before the sign of %s, and a tap on the sign puts it there", async (input, sign) => {
    const onMoveCaret = jest.fn();
    const at = input.search(/\\(?:sum|int)/);
    const view = await render(<MathDraftPreview input={input} caret={at} onMoveCaret={onMoveCaret} />);
    expect(view.getByTestId(`${sign}-caret`, { includeHiddenElements: true })).toBeTruthy();
    await fireEvent.press(view.getByTestId(sign, { includeHiddenElements: true }));
    expect(onMoveCaret).toHaveBeenCalledWith(at);
  });

  it("keeps lim over its limit after a number", async () => {
    const { getAllByTestId } = await render(<MathDraftPreview input={String.raw`$3+\lim_{x\to 0}x$`} showCaret={false} />);
    type Node = { children: (Node | string)[] };
    const text = (node: Node | string): string => (typeof node === "string" ? node : node.children.map(text).join(""));
    const lim = getAllByTestId("math-slot-text").filter((piece) => text(piece as unknown as Node).includes("lim"));
    expect(lim).toHaveLength(1);
    expect(lim[0]).not.toHaveStyle({ marginLeft: -3 });
  });

  it("breaks a long sum before an operation on the keyboard's page, never at a sign", async () => {
    const { getAllByTestId } = await render(
      <MathDraftPreview input={String.raw`$12+34\times -5=6$`} caret={18} size={28} lineHeight={92} />,
    );
    type Node = { children: (Node | string)[] };
    const text = (node: Node | string): string => (typeof node === "string" ? node : node.children.map(text).join(""));
    const pieces = getAllByTestId("math-slot-text").map((node) => text(node as unknown as Node).replace(/\s+/g, " ").trim());
    expect(pieces).toEqual(["12", "+ 34", "× −5", "= 6"]);
  });

  it("stacks a fraction's numerator over its denominator", async () => {
    const { getByTestId } = await render(
      <MathDraftPreview input={String.raw`$\frac{a}{b}$`} showCaret={false} />,
    );
    const frac = getByTestId("math-frac");
    const ids = frac.children.map((child) => (typeof child === "string" ? child : child.props.testID));
    expect(ids).toEqual(["math-slot-num", "math-vinculum", "math-slot-den"]);
  });

  it("draws a square root without an index and an nth root with one", async () => {
    const square = await render(<MathDraftPreview input={String.raw`$\sqrt{2}$`} showCaret={false} />);
    expect(square.getByTestId("math-slot-sqrt")).toBeOnTheScreen();
    expect(square.queryByTestId("math-slot-nroot-index")).toBeNull();
    const cube = await render(<MathDraftPreview input={String.raw`$\sqrt[3]{8}$`} showCaret={false} />);
    expect(cube.getByTestId("math-slot-nroot-index")).toBeOnTheScreen();
    expect(cube.getByTestId("math-slot-sqrt")).toBeOnTheScreen();
  });

  it("raises a superscript and drops a subscript beside their base", async () => {
    const { getByTestId } = await render(
      <MathDraftPreview input={String.raw`$x^{2}y_{1}$`} showCaret={false} />,
    );
    expect(getByTestId("math-sup")).toBeOnTheScreen();
    expect(getByTestId("math-slot-sup")).toBeOnTheScreen();
    expect(getByTestId("math-sub")).toBeOnTheScreen();
    expect(getByTestId("math-slot-sub")).toBeOnTheScreen();
  });

  it("puts a sum's limits over and under it", async () => {
    const { getByTestId, queryByTestId } = await render(
      <MathDraftPreview input={String.raw`$\sum_{i=1}^{n}$`} showCaret={false} />,
    );
    expect(getByTestId("math-slot-sup")).toBeOnTheScreen();
    expect(getByTestId("math-slot-sub")).toBeOnTheScreen();
    expect(queryByTestId("math-integral")).toBeNull();
  });

  it("draws a braced group, absolute value bars, a binomial and a vector arrow", async () => {
    const brace = await render(<MathDraftPreview input="${x}$" showCaret={false} />);
    expect(brace.getByTestId("math-brace")).toBeOnTheScreen();
    expect(brace.getByTestId("math-slot-brace")).toBeOnTheScreen();
    const abs = await render(<MathDraftPreview input="$|x|$" showCaret={false} />);
    expect(abs.getByTestId("math-abs")).toBeOnTheScreen();
    expect(abs.getAllByText("|")).toHaveLength(2);
    const binom = await render(<MathDraftPreview input={String.raw`$\binom{5}{2}$`} showCaret={false} />);
    expect(binom.getByTestId("math-binom")).toBeOnTheScreen();
    expect(binom.getByText("C(")).toBeOnTheScreen();
    expect(binom.getByText(",")).toBeOnTheScreen();
    expect(binom.getByText(")")).toBeOnTheScreen();
    expect(binom.getByTestId("math-slot-binom-n")).toBeOnTheScreen();
    expect(binom.getByTestId("math-slot-binom-k")).toBeOnTheScreen();
    const vec = await render(<MathDraftPreview input={String.raw`$\vec{v}$`} showCaret={false} />);
    expect(vec.getByTestId("math-vec")).toBeOnTheScreen();
    expect(vec.getByText("→")).toBeOnTheScreen();
    expect(vec.getByTestId("math-slot-vec")).toBeOnTheScreen();
  });

  it("keeps a function's name with its parentheses and a set's braces", async () => {
    const call = await render(<MathDraftPreview input={String.raw`$\sin(x)$`} showCaret={false} />);
    expect(call.getByTestId("math-group")).toBeOnTheScreen();
    expect(call.getByText("sin(")).toBeOnTheScreen();
    expect(call.getByText(")")).toBeOnTheScreen();
    const set = await render(<MathDraftPreview input={String.raw`$\{1,2\}$`} showCaret={false} />);
    expect(set.getByTestId("math-group")).toBeOnTheScreen();
    expect(set.getByText("{")).toBeOnTheScreen();
    expect(set.getByText("}")).toBeOnTheScreen();
  });

  it("draws floor and ceiling as a box, and an empty one holds the caret", async () => {
    const floor = await render(<MathDraftPreview input={String.raw`$\lfloor x\rfloor$`} showCaret={false} />);
    expect(floor.getByTestId("math-group")).toBeOnTheScreen();
    expect(floor.getByText("⌊")).toBeOnTheScreen();
    expect(floor.getByText("⌋")).toBeOnTheScreen();
    const ceil = await render(<MathDraftPreview input={String.raw`$\lceil \rceil$`} caret={8} />);
    expect(ceil.getByText("⌈")).toBeOnTheScreen();
    expect(ceil.getByTestId("math-slot-group-caret")).toBeOnTheScreen();
  });

  it("nests a structured slot's pieces inside it", async () => {
    const { getByTestId } = await render(
      <MathDraftPreview input={String.raw`$\sqrt{\frac{1}{x^{2}}}$`} showCaret={false} />,
    );
    const radicand = getByTestId("math-slot-sqrt");
    expect(within(radicand).getByTestId("math-frac")).toBeOnTheScreen();
    expect(within(radicand).getByTestId("math-sup")).toBeOnTheScreen();
  });

  it("moves the caret into a slot's front or back half, or into an empty slot", async () => {
    const onMoveCaret = jest.fn();
    const { getByTestId } = await render(
      <MathDraftPreview input={String.raw`$\frac{12}{}$`} showCaret={false} onMoveCaret={onMoveCaret} />,
    );
    const num = getByTestId("math-slot-num");
    await fireEvent.press(num, press(5));
    await fireEvent(num, "layout", { nativeEvent: { layout: { width: 40, height: 20 } } });
    await fireEvent.press(num, press(5));
    await fireEvent.press(num, press(30));
    await fireEvent.press(getByTestId("math-slot-den"), press(0));
    expect(onMoveCaret.mock.calls).toEqual([[9], [7], [9], [11]]);
  });
});

describe("a draft the composer cannot draw", () => {
  it("reads as typed, reports once, and draws again once the draft changes", async () => {
    // React logs every caught render error; the report below is the point.
    const consoleError = jest.spyOn(console, "error").mockImplementation(() => {});
    const report = jest.spyOn(sentry, "reportMathDraftCrash").mockImplementation(() => {});
    const nodes = jest.spyOn(draftNodes, "findDraftNodes").mockImplementation(() => {
      throw new Error("cannot draw this draft");
    });
    try {
      const view = await render(<MathDraftPreview input="x^{2}" />);
      expect(view.getByTestId("math-draft-as-typed")).toBeTruthy();
      expect(view.getByText("x^{2}")).toBeTruthy();
      // As the drawing: the composer's text field reads the draft, so this is no second stop.
      expect(view.queryByText("x^{2}", READER)).toBeNull();
      expect(report.mock.calls.map(([error]) => (error as Error).message)).toEqual(["cannot draw this draft"]);
      nodes.mockRestore();
      await view.rerender(<MathDraftPreview input="x^{3}" />);
      expect(view.queryByTestId("math-draft-as-typed")).toBeNull();
      expect(view.getByTestId("math-draft-preview")).toBeTruthy();
    } finally {
      nodes.mockRestore();
      report.mockRestore();
      consoleError.mockRestore();
    }
  });

  it("keeps a sent bubble's words, spoken as typed", async () => {
    const consoleError = jest.spyOn(console, "error").mockImplementation(() => {});
    const report = jest.spyOn(sentry, "reportMathDraftCrash").mockImplementation(() => {});
    const nodes = jest.spyOn(draftNodes, "findDraftNodes").mockImplementation(() => {
      throw new Error("cannot draw this draft");
    });
    try {
      const view = await render(<MathDraftPreview input="$x^{2}$" sent showCaret={false} />);
      expect(view.getByLabelText("$x^{2}$", READER)).toBeTruthy();
      expect(view.getByText("$x^{2}$")).toBeTruthy();
    } finally {
      nodes.mockRestore();
      report.mockRestore();
      consoleError.mockRestore();
    }
  });

  it("shows no live value rather than taking the composer down", async () => {
    const consoleError = jest.spyOn(console, "error").mockImplementation(() => {});
    const report = jest.spyOn(sentry, "reportMathDraftCrash").mockImplementation(() => {});
    const answer = jest.spyOn(liveAnswer, "liveAnswer").mockImplementation(() => {
      throw new Error("cannot work this out");
    });
    try {
      const view = await render(<MathLiveAnswer input="3+1" />);
      expect(view.queryByTestId("math-live-answer")).toBeNull();
      // The row keeps its middle, so Send stays on its side.
      expect(view.getByTestId("math-live-answer-none")).toBeTruthy();
      expect(report).toHaveBeenCalledTimes(1);
    } finally {
      answer.mockRestore();
      report.mockRestore();
      consoleError.mockRestore();
    }
  });
});
