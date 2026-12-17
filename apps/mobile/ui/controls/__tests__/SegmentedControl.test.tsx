import { fireEvent, render } from "@testing-library/react-native";

import { SegmentedControl } from "../SegmentedControl";

const SIZES = [
  { key: "small", label: "Small" },
  { key: "medium", label: "Medium" },
  { key: "large", label: "Large" },
] as const;

describe("SegmentedControl", () => {
  it("checks the current choice and reports a new one", async () => {
    const onChange = jest.fn();
    const view = await render(
      <SegmentedControl segments={SIZES} value="medium" onChange={onChange} accessibilityLabel="Text size" />,
    );
    expect(view.getByRole("radio", { name: "Medium" }).props.accessibilityState).toEqual({ checked: true });
    expect(view.getByRole("radio", { name: "Large" }).props.accessibilityState).toEqual({ checked: false });

    await fireEvent.press(view.getByRole("radio", { name: "Large" }));
    expect(onChange).toHaveBeenCalledWith("large");
    await fireEvent.press(view.getByRole("radio", { name: "Medium" }));
    expect(onChange).toHaveBeenCalledTimes(1);
  });

  it("wraps a long label instead of cutting it", async () => {
    // "Yearly · Save 37%" at the largest text size on a small phone.
    const periods = [
      { key: "monthly", label: "Monthly" },
      { key: "yearly", label: "Yearly", suffix: { text: "Save 37%", color: "green" } },
    ] as const;
    const view = await render(
      <SegmentedControl segments={periods} value="monthly" onChange={jest.fn()} maxFontSizeMultiplier={1.3} />,
    );
    expect(view.getByRole("radio", { name: "Yearly · Save 37%" })).toBeOnTheScreen();
    expect(view.getByText("Save 37%")).toHaveStyle({ color: "green" });
    expect(view.getByText("Yearly · Save 37%").props.numberOfLines).toBeUndefined();
    // On a page that caps its text, as far as the page's: "Monthly" never breaks mid-word.
    expect(view.getByText("Monthly").props.maxFontSizeMultiplier).toBe(1.3);
  });

  it("sizes the thumb to one segment once laid out", async () => {
    const view = await render(<SegmentedControl segments={SIZES} value="small" onChange={jest.fn()} />);
    expect(view.queryByTestId("segmented-thumb")).toBeNull();
    await fireEvent(view.getByTestId("segmented"), "layout", {
      nativeEvent: { layout: { width: 308, height: 48, x: 0, y: 0 } },
    });
    expect(view.getByTestId("segmented-thumb")).toHaveStyle({ width: 100 });
  });
});
