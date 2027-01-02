import { fireEvent, render } from "@testing-library/react-native";
import { ScrollView } from "react-native";

import { MathKeyboardBar } from "@/features/chat/components/MathKeyboardBar";
import { useUnitConverter } from "@/features/chat/hooks/useUnitConverter";
import type { MathKeyboardGroup } from "@/lib/math/keyboard/symbols";
import { lightTheme } from "@/lib/theme/colors";

const noop = () => {};

function Pad({ group = "basics" }: { group?: MathKeyboardGroup }) {
  return (
    <MathKeyboardBar
      open
      height={260}
      onInsert={noop}
      onCaret={noop}
      onAsk={noop}
      onStop={noop}
      streaming={false} askHeld={false}
      onBackspace={noop}
      onEnter={noop}
      group={group}
      onGroupChange={noop}
      converter={useUnitConverter(false)}
    />
  );
}

const renderPad = () => render(<Pad />);

// "Greek" and "Converter" sat cut off against buttons once pinned beside them, with no
// sign the row went on.
describe("math keyboard tab row", () => {
  it("fades its cut edge while tabs run on", async () => {
    const view = await renderPad();
    const tabs = view.getByTestId("math-keyboard-tabs");
    expect(view.queryByTestId("scroll-fade-end")).toBeNull();
    await fireEvent(tabs, "layout", { nativeEvent: { layout: { width: 220, height: 36 } } });
    await fireEvent(tabs, "contentSizeChange", 480, 36);
    expect(view.getByTestId("scroll-fade-end")).toHaveStyle({ width: 12 });
    // Scrolled to the end, nothing is cut on the right: the left edge fades instead.
    await fireEvent.scroll(tabs, { nativeEvent: { contentOffset: { x: 260, y: 0 } } });
    expect(view.queryByTestId("scroll-fade-end")).toBeNull();
    expect(view.getByTestId("scroll-fade-start")).toHaveStyle({ width: 12 });
  });

  it("draws no fade when every tab fits", async () => {
    const view = await renderPad();
    const tabs = view.getByTestId("math-keyboard-tabs");
    await fireEvent(tabs, "layout", { nativeEvent: { layout: { width: 480, height: 36 } } });
    await fireEvent(tabs, "contentSizeChange", 400, 36);
    expect(view.queryByTestId("scroll-fade-end")).toBeNull();
    expect(view.queryByTestId("scroll-fade-start")).toBeNull();
  });

  // Reopened on Greek, the row stood at Basics: no tab was marked as the open one.
  it("opens on the page last used, and stays put when another tab is picked", async () => {
    const scrollTo = jest.spyOn(ScrollView.prototype, "scrollTo").mockImplementation(() => undefined);
    const view = await render(<Pad group="greek" />);
    const tabs = view.getByTestId("math-keyboard-tabs");
    await fireEvent(tabs, "layout", { nativeEvent: { layout: { width: 360, height: 44 } } });
    await fireEvent(tabs, "contentSizeChange", 520, 44);
    await fireEvent(view.getByTestId("math-keyboard-tab-place-greek"), "layout", {
      nativeEvent: { layout: { x: 300, y: 0, width: 70, height: 44 } },
    });
    expect(scrollTo.mock.calls).toEqual([[{ x: 256, animated: false }]]);
    await view.rerender(<Pad group="stats" />);
    // The tab picked turns semibold and shifts the rest: the row stays where the user left it.
    await fireEvent(view.getByTestId("math-keyboard-tab-place-greek"), "layout", {
      nativeEvent: { layout: { x: 304, y: 0, width: 68, height: 44 } },
    });
    expect(scrollTo).toHaveBeenCalledTimes(1);
    scrollTo.mockRestore();
  });

  // Owner, 2026-12-26: white keys, the tabs in the app's background colour.
  // Owner, 2026-12-29: the open tab black, the dot of a key that holds more in the accent.
  it("draws white keys under tabs of the page's colour, the open tab black, a held key's dot in the accent", async () => {
    const view = await render(<Pad />);
    expect(view.getByTestId("math-key-digit-7")).toHaveStyle({ backgroundColor: lightTheme.surface });
    expect(view.getByTestId("math-keyboard-tab-trig")).toHaveStyle({ backgroundColor: lightTheme.bg });
    expect(view.getByTestId("math-keyboard-tab-basics")).toHaveStyle({ backgroundColor: lightTheme.text, borderWidth: 0 });
    expect(view.getByText("chat.math_keyboard_group_basics")).toHaveStyle({ color: lightTheme.bg });
    expect(view.getByTestId("math-key-ln-more")).toHaveStyle({ backgroundColor: lightTheme.primary });
  });
});
