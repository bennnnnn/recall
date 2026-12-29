import { render } from "@testing-library/react-native";

import { SheetFormBar } from "../SheetFormBar";

jest.mock("@/lib/theme/colorScheme", () => ({
  useResolvedColorScheme: () => "light",
}));

describe("SheetFormBar", () => {
  it("renders cancel, title, and save with 44pt targets", async () => {
    const { getByTestId, getByText } = await render(
      <SheetFormBar
        title="Rename"
        onCancel={jest.fn()}
        onSave={jest.fn()}
        cancelLabel="Cancel"
        saveLabel="Save"
      />,
    );

    expect(getByText("Rename")).toBeOnTheScreen();
    // A screen reader's heading navigation lands on the sheet's title.
    expect(getByText("Rename").props.accessibilityRole).toBe("header");
    expect(getByText("Cancel")).toBeOnTheScreen();
    expect(getByText("Save")).toBeOnTheScreen();
    expect(getByTestId("sheet-form-cancel")).toHaveStyle({ minHeight: 44 });
    expect(getByTestId("sheet-form-save")).toHaveStyle({ minHeight: 44 });
  });

  it("marks save busy and disabled while saving", async () => {
    const { getByTestId } = await render(
      <SheetFormBar
        title="Name"
        onCancel={jest.fn()}
        onSave={jest.fn()}
        cancelLabel="common.cancel"
        saveLabel="common.save"
        saving
      />,
    );

    expect(getByTestId("sheet-form-save").props.accessibilityState).toEqual({
      disabled: true,
      busy: true,
    });
    expect(getByTestId("sheet-form-cancel").props.accessibilityState).toEqual({
      disabled: true,
    });
  });
});
