import { fireEvent, render } from "@testing-library/react-native";
import { Dimensions } from "react-native";

import { lightTheme } from "@/lib/theme/colors";
import { TextField } from "../TextField";

afterEach(() => jest.restoreAllMocks());

describe("TextField", () => {
  it("labels the box and passes typing through", async () => {
    const onChangeText = jest.fn();
    const view = await render(<TextField label="City" value="" onChangeText={onChangeText} />);
    expect(view.getByText("City")).toBeTruthy();
    await fireEvent.changeText(view.getByLabelText("City"), "Berlin");
    expect(onChangeText).toHaveBeenCalledWith("Berlin");
  });

  it("turns the border indigo while typing and keeps the caller's focus handlers", async () => {
    const onFocus = jest.fn();
    const onBlur = jest.fn();
    const view = await render(<TextField label="Name" onFocus={onFocus} onBlur={onBlur} />);
    const box = view.getByLabelText("Name");
    expect(box).toHaveStyle({ borderColor: lightTheme.border });
    await fireEvent(box, "focus");
    expect(view.getByLabelText("Name")).toHaveStyle({ borderColor: lightTheme.primary });
    await fireEvent(view.getByLabelText("Name"), "blur");
    expect(view.getByLabelText("Name")).toHaveStyle({ borderColor: lightTheme.border });
    expect(onFocus).toHaveBeenCalledTimes(1);
    expect(onBlur).toHaveBeenCalledTimes(1);
  });

  it("shows the error in place of the helper, in red", async () => {
    const view = await render(
      <TextField label="Salary" helper="Yearly, before tax" error="Enter a number" />,
    );
    expect(view.queryByText("Yearly, before tax")).toBeNull();
    expect(view.getByText("Enter a number")).toHaveStyle({ color: lightTheme.danger });
    expect(view.getByLabelText("Salary")).toHaveStyle({ borderColor: lightTheme.danger });
  });

  it("grows taller when multiline", async () => {
    const view = await render(<TextField label="Notes" multiline />);
    expect(view.getByLabelText("Notes")).toHaveStyle({ minHeight: 96, textAlignVertical: "top" });
  });

  // A long paste in a sheet's note pushed its Submit out of view: the box stops at its lines
  // and scrolls inside (24 pt lines, 12 pt padding top and bottom, a 1 pt border); at a large
  // text size the lines are taller, so five lines stay five.
  it.each([
    [1, 5 * 24 + 24 + 2],
    [2, 5 * 48 + 24 + 2],
    // A smaller text size keeps the box's least.
    [0.85, 5 * 24 + 24 + 2],
  ])("stops a multiline box growing at its lines (text size %p)", async (fontScale, maxHeight) => {
    jest.spyOn(Dimensions, "get").mockReturnValue({ width: 375, height: 812, scale: 3, fontScale });
    const view = await render(<TextField label="Note" multiline maxLines={5} />);
    expect(view.getByLabelText("Note")).toHaveStyle({ minHeight: 96, maxHeight });
    const single = await render(<TextField label="Name" maxLines={5} />);
    expect(single.getByLabelText("Name")).not.toHaveStyle({ maxHeight });
  });
});

it("shows a password while its eye is on", async () => {
  const view = await render(<TextField label="Password" secureTextEntry />);
  const hidden = () => view.getByLabelText("Password").props.secureTextEntry;
  expect(hidden()).toBe(true);
  await fireEvent.press(view.getByLabelText("common.show_password"));
  expect(hidden()).toBe(false);
  await fireEvent.press(view.getByLabelText("common.hide_password"));
  expect(hidden()).toBe(true);
});
