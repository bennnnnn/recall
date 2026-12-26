import { act, renderHook } from "@testing-library/react-native";
import { useState } from "react";

import { fakeAndroidBack } from "@/components/__tests__/support/androidBack";
import { useMathKeyboardInsert } from "@/features/chat/hooks/useMathKeyboardInsert";
import { isPadMathDraft } from "@/features/chat/model/padMathDrafts";
import { insideInlineMath } from "@/lib/math/keyboard/draftText";
import { spliceMathBackspace } from "@/lib/math/keyboard/draftSlots";
import { MATH_KEYBOARD_SYMBOLS } from "@/lib/math/keyboard/symbols";
import { clipboardIsImageOnly } from "@/lib/clipboard";

jest.mock("@/lib/clipboard", () => ({
  clipboardIsImageOnly: jest.fn(async () => false),
}));

function useHarness(initial = "", onImageOnlyPaste?: () => void) {
  const [input, setInput] = useState(initial);
  const math = useMathKeyboardInsert({ input, setInput, onImageOnlyPaste });
  return { input, math };
}

describe("useMathKeyboardInsert", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it("normalizes an explicit math-bar paste", async () => {
    const { result } = await renderHook(() => useHarness());
    await act(async () => {
      await result.current.math.pasteText("2 × 3", result.current.math.pastedDraft("2 × 3"));
    });
    expect(result.current.input).toBe("$2 \\times 3$");
  });

  it.each([
    "What is sqrt{81}?",
    "Let x=-5. Evaluate x^2",
    "graph y<2x",
    "The price is $5.00",
    "Use $x^2$ in this formula",
  ])("preserves every native typing step in %s", async (text) => {
    const { result } = await renderHook(() => useHarness());
    for (let i = 1; i <= text.length; i += 1) {
      const next = text.slice(0, i);
      await act(() => result.current.math.onChangeText(next));
      expect(result.current.input).toBe(next);
      expect(result.current.math.forcedSelection).toBeUndefined();
    }
  });

  // Owner's chat, 2026-12-26: this sent `$\\frac y+y=2y`.
  it("leaves nothing of a fraction deleted on the phone's keyboard", async () => {
    const { result } = await renderHook(() => useHarness());
    const type = async (change: (text: string, at: number) => string) => {
      const { input, math } = result.current;
      await act(() => math.onChangeText(change(input, math.selection.start)));
    };
    const back = () => type((text, at) => text.slice(0, at - 1) + text.slice(at));
    await act(() => result.current.math.openMathBar());
    await act(() => result.current.math.insertSymbol(MATH_KEYBOARD_SYMBOLS.find((key) => key.id === "frac")!));
    await type((text, at) => `${text.slice(0, at)}y${text.slice(at)}`);
    await act(() => result.current.math.toggleMathBar());
    expect(result.current.input).toBe("$\\frac{y}{}$");

    await back();
    expect(result.current.input).toBe("$\\frac{}{}$");
    expect(result.current.math.forcedSelection).toEqual({ start: 7, end: 7 });
    await back();
    expect(result.current.input).toBe("");
    for (const letter of "y+y=2y") await type((text, at) => text.slice(0, at) + letter + text.slice(at));
    expect(result.current.input).toBe("y+y=2y");
  });

  it("deletes a pasted italic 𝑥 whole, on the pad and on the phone's keyboard", async () => {
    for (const phone of [false, true]) {
      const { result } = await renderHook(() => useHarness("$y𝑥$"));
      await act(() => result.current.math.moveCaret(5));
      await act(() => result.current.math.openMathBar());
      if (phone) await act(() => result.current.math.toggleMathBar());
      await act(() => (phone ? result.current.math.onChangeText("$y𝑥") : result.current.math.backspace()));
      expect(result.current.input).toBe("$y$");
    }
  });

  it("steps over a pasted italic 𝑥, and empties a box of it whole", async () => {
    const line = await renderHook(() => useHarness("$y𝑥$"));
    await act(() => line.result.current.math.moveCaret(4));
    await act(() => line.result.current.math.openMathBar());
    await act(() => line.result.current.math.stepCaret("left"));
    await act(() => line.result.current.math.backspace());
    expect(line.result.current.input).toBe("$𝑥$");

    expect(spliceMathBackspace("$\\frac{𝑥}{y}$", { start: 7, end: 7 })).toEqual({
      text: "$\\frac{}{y}$",
      selection: { start: 7, end: 7 },
    });
  });

  it("trusts native replacements even when the last selection event is stale", async () => {
    const { result } = await renderHook(() => useHarness("Let x=-5. Evaluate x^2"));
    await act(() => result.current.math.moveCaret(21));
    await act(() => result.current.math.onChangeText("Let x=-6. Evaluate x^2"));
    expect(result.current.input).toBe("Let x=-6. Evaluate x^2");
    expect(result.current.math.forcedSelection).toBeUndefined();
  });

  it("preserves coalesced native math input without treating it as a paste", async () => {
    const { result } = await renderHook(() => useHarness());
    await act(() => {
      result.current.math.onChangeText("Let x=-5. Evaluate ");
      result.current.math.onChangeText("Let x=-5. Evaluate x^");
      result.current.math.onChangeText("Let x=-5. Evaluate x^2");
    });
    expect(result.current.input).toBe("Let x=-5. Evaluate x^2");
  });

  it("does not render again for a selection event that repeats the caret typing already moved", async () => {
    let renders = 0;
    const { result } = await renderHook(() => {
      renders += 1;
      return useHarness("Hi");
    });
    const selectionEvent = (start: number, end = start) =>
      ({ nativeEvent: { selection: { start, end } } }) as Parameters<
        typeof result.current.math.onSelectionChange
      >[0];

    await act(() => result.current.math.onChangeText("Hi!"));
    const afterTyping = renders;
    const caret = result.current.math.selection;
    expect(caret).toEqual({ start: 3, end: 3 });

    await act(() => result.current.math.onSelectionChange(selectionEvent(3)));
    expect(renders).toBe(afterTyping);
    expect(result.current.math.selection).toBe(caret);

    // A real move still lands.
    await act(() => result.current.math.onSelectionChange(selectionEvent(0, 2)));
    expect(renders).toBe(afterTyping + 1);
    expect(result.current.math.selection).toEqual({ start: 0, end: 2 });
    expect(result.current.math.forcedSelection).toBeUndefined();
  });

  it.each([
    ["$7$", 2, "$x^2+\\sqrt2$", "$7x^{2} + \\sqrt{2}$"],
    ["$7+$", 3, "2 × 3", "$7+2 \\times 3$"],
    ["$\\frac{}{2}$", 7, "$$x^2$$", "$\\frac{x^{2}}{2}$"],
    ["$7$", 2, "$x$ and $y$", "$7$ $x$ and $y$"],
    ["$\\pi$", 4, "$x+1$", "$\\pi x + 1$"],
    ["$x$", 1, "$2\\pi$", "$2\\pi x$"],
    ["$\\pi$", 4, "x", "$\\pi x$"],
    ["$x$", 1, "\\pi", "$\\pi x$"],
    ["", 0, "$x_\\alpha^2$", "$x_{\\alpha}^{2}$"],
  ])("joins what is pasted into %s to the formula the caret is in", async (draft, at, text, joined) => {
    const { result } = await renderHook(() => useHarness(draft));
    await act(() => { result.current.math.onSelectionChange({ nativeEvent: { selection: { start: at, end: at } } } as never); });
    const made = result.current.math.pastedDraft(text);
    expect(made.draft).toBe(joined);
    // The next key types into the formula, never after its `$`.
    expect(insideInlineMath(made.draft, made.caret)).toBe(true);
  });

  it("normalizes math-bar paste even when replacing a longer selection", async () => {
    const { result } = await renderHook(() => useHarness("abcdefgh"));
    await act(() => {
      result.current.math.onSelectionChange({
        nativeEvent: { selection: { start: 0, end: 8 } },
      } as Parameters<typeof result.current.math.onSelectionChange>[0]);
    });
    await act(async () => {
      await result.current.math.pasteText("2 × 3", result.current.math.pastedDraft("2 × 3"));
    });
    expect(result.current.input).toBe("$2 \\times 3$");
  });

  // A draft saved as the app closed came back as `$\frac{5}{3}$` in the field.
  it("starts another owner's draft fresh, its maths drawn and the caret after them", async () => {
    const { result, rerender } = await renderHook(
      ({ draftRevision }: { draftRevision: number }) => useMathKeyboardInsert({ input: "$x^2$ is", setInput: jest.fn(), draftRevision }),
      { initialProps: { draftRevision: 1 } },
    );
    await act(() => result.current.toggleMathBar());
    await act(() => result.current.moveCaret(1));
    expect(result.current.showMathPreview).toBe(true);
    await rerender({ draftRevision: 2 });
    expect(result.current.showMathPreview).toBe(true);
    expect(result.current.mathBarOpen).toBe(false);
    const end = "$x^2$ is".length;
    expect(result.current.selection).toEqual({ start: end, end });
  });

  // The switch's render still held the pad's preview from the last draft: the next draft,
  // typed by hand, was marked as the pad's.
  it("does not mark the next owner's typed draft as the pad's on the switch", async () => {
    const typed = "The price is $5 and $x$";
    const { result, rerender } = await renderHook(
      ({ input, draftRevision }: { input: string; draftRevision: number }) =>
        useMathKeyboardInsert({ input, setInput: jest.fn(), draftRevision }),
      { initialProps: { input: "$y^2$", draftRevision: 1 } },
    );
    await act(() => result.current.toggleMathBar());
    expect(result.current.showMathPreview).toBe(true);
    await rerender({ input: typed, draftRevision: 2 });
    expect(isPadMathDraft(typed)).toBe(false);
    expect(result.current.showMathPreview).toBe(false);
  });

  it.each(["hello", "The price is $5", "$x$ typed by hand"])(
    "leaves another owner's typed draft %p as text, the phone's caret at its end",
    async (input) => {
      const { result, rerender } = await renderHook(
        ({ draftRevision }: { draftRevision: number }) => useMathKeyboardInsert({ input, setInput: jest.fn(), draftRevision }),
        { initialProps: { draftRevision: 1 } },
      );
      await rerender({ draftRevision: 2 });
      expect(result.current.showMathPreview).toBe(false);
      expect(result.current.forcedSelection).toBeUndefined();
      expect(result.current.selection).toEqual({ start: input.length, end: input.length });
    },
  );

  it("pins the caret after the last formula when the bar closes", async () => {
    const { result } = await renderHook(() => useHarness("solve $x^2+1$"));
    await act(() => {
      result.current.math.toggleMathBar();
    });
    await act(() => {
      result.current.math.toggleMathBar();
    });
    const n = "solve $x^2+1$".length;
    expect(result.current.math.selection).toEqual({ start: n, end: n });
    expect(result.current.math.selection.start).not.toBe(0);
  });

  it.each([
    ["solve $x^2+1$", "solve $x^2+1$".length - 1], // back inside the formula
    ["$x$ costs 5$", "$x$ costs 5$".length], // this `$` closes nothing
    ["$$x^2$$", "$$x^2$$".length], // before one `$` of the two it would split them
    ["$\\pi+1$", 1, 3], // the phone's caret stood inside `\pi`: before it
    ["$\\pi+1$", 5, 5],
  ])("opens the pad on %s with the caret at %i", async (input, at, from = input.length) => {
    const { result } = await renderHook(() => useHarness(input));
    await act(() => { result.current.math.onSelectionChange({ nativeEvent: { selection: { start: from, end: from } } } as never); });
    await act(() => { result.current.math.toggleMathBar(); });
    expect(result.current.math.selection).toEqual({ start: at, end: at });
  });

  it("puts the pad down on Android Back, as ABC does, and leaves later Backs to the screen", async () => {
    const back = fakeAndroidBack();
    const { result } = await renderHook(() => useHarness("solve $x^2+1$"));
    expect(back.press()).toBe(false);
    await act(() => {
      result.current.math.toggleMathBar();
    });
    expect(result.current.math.resumeMathOnFocus).toBe(true);

    let handled = false;
    await act(() => {
      handled = back.press();
    });

    expect(handled).toBe(true);
    expect(result.current.math.mathBarOpen).toBe(false);
    // The next tap on the field asks for the phone's keyboard, the caret after the maths.
    expect(result.current.math.resumeMathOnFocus).toBe(false);
    const n = "solve $x^2+1$".length;
    expect(result.current.math.selection).toEqual({ start: n, end: n });
    expect(back.press()).toBe(false);
    jest.restoreAllMocks();
  });

  it("does not replace a derivative with raw frac when a slash is dropped", async () => {
    const der2 = MATH_KEYBOARD_SYMBOLS.find((spec) => spec.id === "der2");
    if (!der2) throw new Error("missing der2");
    const { result } = await renderHook(() => useHarness());
    await act(() => result.current.math.insertSymbol(der2));
    const formula = result.current.input;
    expect(formula).toBe("$\\frac{d^{2}}{dx^{2}}$");
    await act(() => result.current.math.onChangeText(formula.replaceAll("\\", "")));
    expect(result.current.input).toBe("$\\frac{d^{2}}{dx^{}}$");
  });

  it("keeps a finished delete when a later edit brings the raw command back", async () => {
    const der2 = MATH_KEYBOARD_SYMBOLS.find((spec) => spec.id === "der2");
    if (!der2) throw new Error("missing der2");
    const { result } = await renderHook(() => useHarness());
    await act(() => result.current.math.insertSymbol(der2));
    await act(() => result.current.math.backspace());
    const peeled = result.current.input;
    expect(peeled).toBe("$\\frac{d^{2}}{dx^{}}$");
    await act(() => result.current.math.onChangeText("$frac{d^{2}}{dx^{2}}$"));
    expect(result.current.input).toBe(peeled);
  });

  it("does not probe the clipboard for ordinary typing", async () => {
    const { result } = await renderHook(() => useHarness("", jest.fn()));
    await act(() => {
      result.current.math.onChangeText("because");
    });
    expect(clipboardIsImageOnly).not.toHaveBeenCalled();
  });

  it("probes the clipboard for a math-glyph paste", async () => {
    const { result } = await renderHook(() => useHarness("", jest.fn()));
    await act(() => {
      result.current.math.onChangeText("√16+x=20");
    });
    expect(clipboardIsImageOnly).toHaveBeenCalled();
  });
});
