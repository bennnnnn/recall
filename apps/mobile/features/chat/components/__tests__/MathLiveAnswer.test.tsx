import { Dimensions, StyleSheet } from "react-native";
import { act, render } from "@testing-library/react-native";

import { mathHeight } from "@/components/rich/MathText";
import type { CalculatorAnswer } from "@/features/chat/api";
import { api } from "@/lib/api";
import { MATH_LIVE_ANSWER_HEIGHT, MathLiveAnswer } from "@/features/chat/components/MathLiveAnswer";
import { PAD_DRAFT_SIZE } from "@/features/chat/components/mathDraftSize";

jest.mock("@/lib/api", () => ({ api: { calculate: jest.fn() } }));

// Each mount of the answer's scroll, so a test sees it start again for each new answer.
const mockScrollMounts: number[] = [];
jest.mock("@/components/rich/clippedScroll", () => {
  const { useState } = jest.requireActual<typeof import("react")>("react");
  return {
    useFlashWhenClipped: () => {
      const [mount] = useState(() => mockScrollMounts.push(mockScrollMounts.length + 1));
      return { onScrollBeginDrag: () => mount };
    },
  };
});

// `t` that fills in `{{value}}`, so the screen reader's words can be checked.
jest.mock("react-i18next", () => {
  const words: Record<string, string> = { "chat.math_live_undefined": "undefined", "chat.math_live_answer_a11y": "Answer: {{value}}" };
  const t = (key: string, options?: { value?: string }) =>
    (words[key] ?? key).replace("{{value}}", options?.value ?? "");
  return { useTranslation: () => ({ t, i18n: { language: "en" }, ready: true }) };
});

type Node = { children: (Node | string)[] };
const text = (node: Node | string): string =>
  typeof node === "string" ? node : node.children.map(text).join("");

async function shown(input: string): Promise<string> {
  const { getByTestId } = await render(<MathLiveAnswer input={input} />);
  // MathText spaces with a thin space; read it as a plain one.
  return text(getByTestId("math-live-answer") as unknown as Node).replace(/\s+/g, " ");
}

type Styled = { props?: { style?: unknown }; children?: (Styled | string)[] | null };
const sizes = (node: Styled | string): number[] => {
  if (typeof node === "string") return [];
  const own = (StyleSheet.flatten(node.props?.style as never) as { fontSize?: number } | undefined)?.fontSize;
  return [...(own ? [own] : []), ...(node.children ?? []).flatMap(sizes)];
};

/** The largest text the answer draws: its digits' size. */
async function sizeOf(input: string): Promise<number> {
  const { getByTestId } = await render(<MathLiveAnswer input={input} />);
  return Math.max(...sizes(getByTestId("math-live-answer") as unknown as Styled));
}

type Scrolled = { props: { horizontal?: boolean; style?: unknown; contentContainerStyle?: unknown }; children?: (Scrolled | string)[] | null };
const scrollsOf = (node: Scrolled | string): Scrolled[] =>
  typeof node === "string"
    ? []
    : [...(node.props.horizontal ? [node] : []), ...(node.children ?? []).flatMap(scrollsOf)];

const atTextSize = (fontScale: number) =>
  jest.spyOn(Dimensions, "get").mockReturnValue({ width: 390, height: 844, scale: 3, fontScale });

describe("MathLiveAnswer", () => {
  beforeEach(() => atTextSize(1));
  afterEach(() => jest.restoreAllMocks());

  it("tells a screen reader the value: undefined, or each branch", async () => {
    const label = async (input: string) => {
      const { getByTestId } = await render(<MathLiveAnswer input={input} />);
      return getByTestId("math-live-answer").props.accessibilityLabel as string;
    };
    expect(await label("$1\\div 0$")).toBe("Answer: undefined");
    expect(await label("$1\\pm 1$")).toBe("Answer: 1 - 1 = 0, 1 + 1 = 2");
  });

  it("keeps the branches when their values alone would be no lower", async () => {
    atTextSize(1.12);
    // Its values are fractions too: as tall as the branches, so the branches stay.
    expect(await shown("$\\frac{1}{2}\\pm 1$")).toMatch(/12 − 1 = −12/);
  });

  it("shows only the values when a larger text size makes the branches taller than the row", async () => {
    atTextSize(1.3);
    expect(await shown("$\\frac{-3\\pm\\sqrt{9-8}}{2}$")).toMatch(/^\W*= −2, −1$/);
  });

  it("scrolls an answer wider than its row sideways, centred while it fits", async () => {
    const wide = "$123456\\times 7\\pm 98765\\times 4$";
    const { getByTestId, rerender } = await render(<MathLiveAnswer input={wide} />);
    const [scroll] = scrollsOf(getByTestId("math-live-answer") as unknown as Scrolled);
    expect(scroll?.props).toMatchObject({ horizontal: true, accessible: false, importantForAccessibility: "no" });
    // The row's full height, so a tall answer's flashed bar stays inside the row.
    expect(StyleSheet.flatten(scroll!.props.style as never)).toMatchObject({ alignSelf: "stretch" });
    expect(StyleSheet.flatten(scroll!.props.contentContainerStyle as never)).toMatchObject({
      flexGrow: 1,
      alignItems: "center",
      justifyContent: "center",
    });
    // The flash hook's handlers reach the scroll, and each new answer starts it again, so
    // its bar flashes once per wide answer.
    expect((scroll!.props as { onScrollBeginDrag?: unknown }).onScrollBeginDrag).toBeInstanceOf(Function);
    const mounts = mockScrollMounts.length;
    await rerender(<MathLiveAnswer input={wide} />);
    expect(mockScrollMounts.length).toBe(mounts);
    await rerender(<MathLiveAnswer input={"$123456\\times 8\\pm 98765\\times 4$"} />);
    expect(mockScrollMounts.length).toBe(mounts + 1);
  });

  it("draws a value at the draft's size, and the two branches of ± smaller", async () => {
    expect(await sizeOf("$2+1$")).toBe(PAD_DRAFT_SIZE);
    expect(await sizeOf("$2\\pm 1$")).toBe(20);
    expect(await sizeOf("$1\\div 3$")).toBe(PAD_DRAFT_SIZE);
    // A larger system text size grows a stacked fraction past the row: the smaller size.
    atTextSize(1.3);
    expect(await sizeOf("$1\\div 3$")).toBe(20);
    // At twice the size even that is cut: the fraction is drawn as large as the row holds.
    atTextSize(2);
    const doubled = await sizeOf("$1\\div 3$");
    expect(mathHeight("= \\frac{1}{3}", doubled) * 2).toBeLessThanOrEqual(MATH_LIVE_ANSWER_HEIGHT + 2);
    expect(doubled).toBeGreaterThan(10);
  });

  it("writes out the branches of a ± draft that fits its row", async () => {
    expect(await shown("$2\\pm 1$")).toContain("2 − 1 = 1, 2 + 1 = 3");
    // A fraction in each branch is no taller than a fraction answer.
    const quadratic = await shown("$\\frac{-3\\pm\\sqrt{9-8}}{2}$");
    expect(quadratic).toContain("2 = −2,");
    expect(quadratic).not.toMatch(/^\W*=/);
  });

  it("shows only the values when the branches would be taller than the row", async () => {
    // A fraction in a fraction, echoed in each branch, is taller than the row holds.
    expect(await shown("$\\frac{1}{1+\\frac{1}{2}}\\pm 1$")).toContain("= −13, 53");
    // At a large text size a raised power under the root lifts its bar past the row's top.
    atTextSize(1.3);
    expect(await shown("$\\frac{-3\\pm\\sqrt{3^{2}-4\\cdot 1\\cdot 2}}{2}$")).toMatch(/^\W*= −2, −1$/);
  });
});

describe("MathLiveAnswer, a draft the server answers", () => {
  const calculate = jest.mocked(api.calculate);
  const value = (latex: string): CalculatorAnswer => ({ kind: "value", latex });
  const wait = (ms = 400) => act(async () => { await jest.advanceTimersByTimeAsync(ms); });
  const line = (node: unknown) => text(node as Node).replace(/\s+/g, " ");

  beforeEach(() => {
    jest.useFakeTimers();
    calculate.mockReset();
  });
  afterEach(() => jest.useRealTimers());

  it("asks once the typing pauses, and shows only the draft's own answer", async () => {
    calculate.mockImplementation(async (_token, draft) => value(`= ${draft.length} y`));
    const { getByTestId, rerender } = await render(<MathLiveAnswer input="$x+x$" token="t" />);
    await wait(200);
    await rerender(<MathLiveAnswer input="$x+x+x$" token="t" />);
    await wait();
    expect(calculate.mock.calls.map((call) => call[1])).toEqual(["x+x+x"]);
    expect(line(getByTestId("math-live-answer"))).toContain("5");
    await rerender(<MathLiveAnswer input="$x+x+x+$" token="t" />);
    expect(line(getByTestId("math-live-answer"))).toBe("");
    // Back over the same draft: its answer is at hand.
    await rerender(<MathLiveAnswer input="$x+x+x$" token="t" />);
    expect(line(getByTestId("math-live-answer"))).toContain("5");
    expect(calculate).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["a calculation the phone works out", "$3+4$", { token: "t" }],
    ["a box still empty", "$\\frac{x}{}$", { token: "t" }],
    ["an operation with nothing after it", "$x\\times $", { token: "t" }],
    ["words around the maths", "solve $x+x$", { token: "t" }],
    ["no connection", "$x+x$", { token: "t", isOffline: true }],
    ["no account", "$x+x$", { token: null }],
  ])("does not ask for %s", async (_name, input, props) => {
    await render(<MathLiveAnswer input={input} {...props} />);
    await wait();
    expect(calculate).not.toHaveBeenCalled();
  });

  it("asks about a power of a negative with no real value, and shows its complex answer", async () => {
    calculate.mockResolvedValue(value("= 2 i"));
    const view = await render(<MathLiveAnswer input="$(-4)^{0.5}$" token="t" />);
    await wait();
    expect(calculate.mock.calls.map((call) => call[1])).toEqual(["(-4)^{0.5}"]);
    expect(text(view.getByTestId("math-live-answer") as unknown as Node).replace(/\s+/g, "")).toBe("=2i");
  });

  it("drops the call of a draft left behind, and never shows its late answer", async () => {
    const calls: { draft: string; signal: AbortSignal; land: (answer: CalculatorAnswer) => void }[] = [];
    calculate.mockImplementation((_token, draft, init) =>
      new Promise((land) => { calls.push({ draft, signal: init!.signal as AbortSignal, land }); }));
    const { getByTestId, rerender } = await render(<MathLiveAnswer input="$x+x$" token="t" />);
    await wait();
    await rerender(<MathLiveAnswer input="$y+y$" token="t" />);
    await wait();
    expect(calls.map((call) => call.draft)).toEqual(["x+x", "y+y"]);
    expect(calls.map((call) => call.signal.aborted)).toEqual([true, false]);
    await act(async () => { calls[1]!.land(value("= 2 y")); });
    await act(async () => { calls[0]!.land(value("= 2 x")); });
    expect(line(getByTestId("math-live-answer"))).toContain("2y");
    await rerender(<MathLiveAnswer input="" token="t" />);
    expect(line(getByTestId("math-live-answer"))).toBe("");
  });

  it("asks again for a draft whose call failed, and never for one with nothing to show", async () => {
    calculate.mockRejectedValueOnce(new Error("busy"));
    const { getByTestId, rerender } = await render(<MathLiveAnswer input="$x+x$" token="t" />);
    await wait();
    calculate.mockResolvedValueOnce({ kind: null, latex: "" });
    await rerender(<MathLiveAnswer input="$xy$" token="t" />);
    await wait();
    calculate.mockResolvedValueOnce(value("= 2 x"));
    await rerender(<MathLiveAnswer input="$x+x$" token="t" />);
    await wait();
    expect(line(getByTestId("math-live-answer"))).toContain("2x");
    await rerender(<MathLiveAnswer input="$xy$" token="t" />);
    await wait();
    expect(calculate.mock.calls.map((call) => call[1])).toEqual(["x+x", "xy", "x+x"]);
  });

  it("words an equation with no real solution in the app's language", async () => {
    calculate.mockResolvedValueOnce({ kind: "no_real_solution", latex: "" });
    const { getByTestId } = await render(<MathLiveAnswer input="$\\sin(x)=2$" token="t" />);
    await wait();
    expect(getByTestId("math-live-answer").props.accessibilityLabel).toBe("Answer: chat.math_live_no_real_solution");
  });

  it("words an equation with no solution in the app's language, and shows nothing for a failed call", async () => {
    calculate.mockResolvedValueOnce({ kind: "no_solution", latex: "" });
    const { getByTestId, rerender } = await render(<MathLiveAnswer input="$x=x+1$" token="t" />);
    await wait();
    expect(getByTestId("math-live-answer").props.accessibilityLabel).toBe("Answer: chat.math_live_no_solution");
    calculate.mockRejectedValueOnce(new Error("down"));
    await rerender(<MathLiveAnswer input="$x=x+2$" token="t" />);
    await wait();
    expect(line(getByTestId("math-live-answer"))).toBe("");
  });

  it.each(["true", "false"] as const)("says a comparison of numbers is %s in the app's language", async (kind) => {
    calculate.mockResolvedValueOnce({ kind, latex: "" });
    const { getByTestId } = await render(<MathLiveAnswer input="$2<3$" token="t" />);
    await wait();
    expect(getByTestId("math-live-answer").props.accessibilityLabel).toBe(`Answer: chat.math_live_${kind}`);
  });
});

describe("an unfinished draft", () => {
  beforeEach(() => { jest.useFakeTimers(); });
  afterEach(() => { jest.useRealTimers(); });
  const pass = (ms: number) => act(async () => { jest.advanceTimersByTime(ms); });

  it("shows a warning sign after a pause, offline too, and drops it at the next key", async () => {
    const { getByTestId, queryByTestId, rerender } = await render(<MathLiveAnswer input="$4+$" isOffline />);
    expect(queryByTestId("math-live-unfinished")).toBeNull();
    await pass(700);
    expect(getByTestId("math-live-unfinished", { includeHiddenElements: true })).toBeTruthy();
    expect(getByTestId("math-live-answer").props.accessibilityLabel).toBe("chat.math_live_unfinished");
    await rerender(<MathLiveAnswer input="$4+3$" isOffline />);
    expect(queryByTestId("math-live-unfinished")).toBeNull();
    expect(getByTestId("math-live-answer").props.accessibilityLabel).toBe("Answer: 7");
  });

  it("shows none while the keys keep coming", async () => {
    const { queryByTestId, rerender } = await render(<MathLiveAnswer input="$4+$" isOffline />);
    await pass(500);
    await rerender(<MathLiveAnswer input="$4+3$" isOffline />);
    await pass(500);
    await rerender(<MathLiveAnswer input="$4+3+$" isOffline />);
    await pass(500);
    expect(queryByTestId("math-live-unfinished")).toBeNull();
  });

  it("waits again at each key typed into a box while another is empty", async () => {
    const { getByTestId, queryByTestId, rerender } = await render(<MathLiveAnswer input="$\\frac{}{}$" isOffline />);
    for (const top of ["1", "12", "123"]) {
      await pass(300);
      await rerender(<MathLiveAnswer input={`$\\frac{${top}}{}$`} isOffline />);
      expect(queryByTestId("math-live-unfinished")).toBeNull();
    }
    await pass(700);
    expect(getByTestId("math-live-unfinished", { includeHiddenElements: true })).toBeTruthy();
  });
});
