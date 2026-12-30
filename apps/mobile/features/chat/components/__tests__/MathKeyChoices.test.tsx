import { act, fireEvent, render, screen } from "@testing-library/react-native";
import { BackHandler, View } from "react-native";

import { MathKeyboardBar } from "@/features/chat/components/MathKeyboardBar";
import { useUnitConverter } from "@/features/chat/hooks/useUnitConverter";
import { onTouchHeld } from "@/features/chat/drawer/heldTouch";
import { choiceAt, choicesFrame } from "@/lib/math/keyboard/choices";
import { heldKeys } from "@/lib/math/keyboard/holds";
import { padRows } from "@/lib/math/keyboard/pages";
import { MATH_KEYBOARD_GROUPS, type MathKeyboardGroup, type SymbolPage } from "@/lib/math/keyboard/symbols";

const inserted: string[] = [];
const noop = () => {};
beforeEach(() => { inserted.length = 0; });

function Pad({ open = true, group = "basics" }: { open?: boolean; group?: MathKeyboardGroup }) {
  return (
    <MathKeyboardBar
      open={open} height={330} group={group} onGroupChange={noop}
      onInsert={(spec) => inserted.push(spec.id)} onCaret={noop} onBackspace={noop} onEnter={noop}
      onAsk={noop} onStop={noop} streaming={false} askHeld={false} converter={useUnitConverter(false)}
    />
  );
}

const WIDTH = 375;
async function hold(id: string) {
  await fireEvent(screen.getByTestId("math-keyboard-pad"), "layout", { nativeEvent: { layout: { width: WIDTH, height: 330 } } });
  await fireEvent(screen.getByTestId(`math-key-${id}`), "longPress");
}

describe("a held key", () => {
  it("opens its choices, and a tap types one and puts them away", async () => {
    await render(<Pad />);
    await hold("sq");
    expect(inserted).toEqual([]);
    await fireEvent.press(screen.getByTestId("math-choice-cube"));
    expect(inserted).toEqual(["cube"]);
    expect(screen.queryByTestId("math-key-choices")).toBeNull();
  });

  it("closes its choices on Android Back, before the pad", async () => {
    const listen = jest.spyOn(BackHandler, "addEventListener");
    await render(<Pad />);
    await hold("sq");
    const back = listen.mock.calls.at(-1)?.[1];
    let taken: boolean | null | undefined;
    await act(async () => { taken = back?.({} as never); });
    expect(taken).toBe(true);
    expect(screen.queryByTestId("math-key-choices")).toBeNull();
    listen.mockRestore();
  });

  it("types the choice the finger slid to when it lets go", async () => {
    await render(<Pad />);
    await hold("eq");
    const key = screen.getByTestId("math-key-eq");
    const place = screen.getByTestId("math-key-choices").props.style as object[];
    const { left, top, width } = Object.assign({}, ...place) as { left: number; top: number; width: number };
    await fireEvent(key, "touchMove", { nativeEvent: { pageX: left + width - 10, pageY: top + 20 } });
    await fireEvent(key, "touchEnd");
    expect(inserted).toEqual(["approx"]);
  });

  it("finds the finger where the pad stands on the page, not in the window", async () => {
    type Measured = (x: number, y: number, width: number, height: number, pageX: number, pageY: number) => void;
    const measure = jest.spyOn(View.prototype as unknown as { measure: (done: Measured) => void }, "measure")
      .mockImplementation((done) => done(0, 0, WIDTH, 330, 12, 440));
    await render(<Pad />);
    await hold("eq");
    const { left, top, width } = Object.assign({}, ...(screen.getByTestId("math-key-choices").props.style as object[])) as { left: number; top: number; width: number };
    const key = screen.getByTestId("math-key-eq");
    await fireEvent(key, "touchMove", { nativeEvent: { pageX: 12 + left + width - 10, pageY: 440 + top + 20 } });
    await fireEvent(key, "touchEnd");
    measure.mockRestore();
    expect(inserted).toEqual(["approx"]);
  });

  it("types the choice a quick flick ended on, lifted before the pad drew it", async () => {
    await render(<Pad />);
    await hold("eq");
    const touch = screen.getByTestId("math-key-eq").props as Record<"onTouchMove" | "onTouchEnd", (event: object) => void>;
    const { left, top, width } = Object.assign({}, ...(screen.getByTestId("math-key-choices").props.style as object[])) as { left: number; top: number; width: number };
    await act(async () => {
      for (const pageX of [left + 10, left + width - 10]) touch.onTouchMove({ nativeEvent: { pageX, pageY: top + 20 } });
      touch.onTouchEnd({ nativeEvent: {} });
    });
    expect(inserted).toEqual(["approx"]);
    expect(screen.queryByTestId("math-key-choices")).toBeNull();
  });

  it("keeps the held touch from the drawer's edge swipe", async () => {
    const leaveTouch = jest.fn();
    const unregister = onTouchHeld(leaveTouch);
    await render(<Pad />);
    await fireEvent.press(screen.getByTestId("math-key-eq"));
    expect(leaveTouch).not.toHaveBeenCalled();
    await hold("eq");
    expect(leaveTouch).toHaveBeenCalledTimes(1);
    unregister();
  });

  it("types nothing when the system takes the touch, and a tap still chooses", async () => {
    await render(<Pad />);
    await hold("eq");
    const key = screen.getByTestId("math-key-eq");
    const { left, top, width } = Object.assign({}, ...(screen.getByTestId("math-key-choices").props.style as object[])) as { left: number; top: number; width: number };
    await fireEvent(key, "touchMove", { nativeEvent: { pageX: left + width - 10, pageY: top + 20 } });
    await fireEvent(key, "touchCancel");
    await fireEvent(key, "touchEnd");
    expect(inserted).toEqual([]);
    await fireEvent.press(screen.getByTestId("math-choice-approx"));
    expect(inserted).toEqual(["approx"]);
  });

  it("keeps the choices up when let go elsewhere, until a tap away", async () => {
    await render(<Pad />);
    await hold("parens");
    await fireEvent(screen.getByTestId("math-key-parens"), "touchEnd");
    expect(screen.getByTestId("math-key-choices")).toBeTruthy();
    await fireEvent.press(screen.getByTestId("math-key-choices-away", { includeHiddenElements: true }));
    expect(screen.queryByTestId("math-key-choices")).toBeNull();
    expect(inserted).toEqual([]);
  });

  it("forgets the choices when the pad closes", async () => {
    const view = await render(<Pad />);
    await hold("sq");
    await view.rerender(<Pad open={false} />);
    await view.rerender(<Pad />);
    expect(screen.queryByTestId("math-key-choices")).toBeNull();
  });

  it("marks the keys that hold more, and gives a screen reader the choices", async () => {
    await render(<Pad />);
    expect(screen.getByTestId("math-key-ln-more")).toBeTruthy();
    expect(screen.queryByTestId("math-key-digit-7-more")).toBeNull();
    const ln = screen.getByTestId("math-key-ln");
    expect(ln.props.accessibilityActions).toEqual([
      { name: "euler", label: "e to the power" },
      { name: "e-const", label: "e" },
    ]);
    await act(async () => { ln.props.onAccessibilityAction({ nativeEvent: { actionName: "euler" } }); });
    expect(inserted).toEqual(["euler"]);
  });
});

// Owner, 2026-12-29.
it("holds the common Greek letters under θ on Trig, and not on the Greek page that shows them", () => {
  expect(heldKeys("trig", "theta").map((key) => key.label).join("")).toBe("αβγδφωλμΔ");
  expect(heldKeys("greek", "theta")).toEqual([]);
});

describe("where the choices open", () => {
  const pages = MATH_KEYBOARD_GROUPS.filter((group): group is SymbolPage => group !== "converter");

  it.each([320, 375, 440, 744])("stays inside a pad %i wide, and every choice can be slid to", (padWidth) => {
    for (const page of pages) {
      padRows(page).forEach((keys, row) => keys.forEach((cell, col) => {
        const choices = cell.kind === "insert" ? heldKeys(page, cell.spec.id) : [];
        if (choices.length === 0) return;
        const frame = choicesFrame({ row, col, count: choices.length, keyHeight: 44, padWidth });
        expect(frame.left).toBeGreaterThanOrEqual(0);
        expect(frame.left + frame.width).toBeLessThanOrEqual(padWidth);
        expect(frame.top).toBeGreaterThanOrEqual(0);
        expect(frame.choiceWidth).toBeGreaterThanOrEqual(44);
        choices.forEach((_, at) => {
          const x = frame.left + 4 + ((at % frame.perLine) + 0.5) * frame.choiceWidth;
          const y = frame.top + 4 + (Math.floor(at / frame.perLine) + 0.5) * 44;
          expect(choiceAt(frame, choices.length, x, y)).toBe(at);
        });
        expect(choiceAt(frame, choices.length, frame.left + 10, frame.top + frame.height + 20)).toBeNull();
      }));
    }
  });
});
