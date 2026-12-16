import { fireEvent, render } from "@testing-library/react-native";

import { darkTheme, lightTheme } from "@/lib/theme/colors";

import { HEADER_BUTTON_SIZE, HeaderButton, HeaderButtonGroup } from "../HeaderButton";

let mockScheme: "light" | "dark" = "light";
jest.mock("@/lib/theme/colorScheme", () => ({ useResolvedColorScheme: () => mockScheme }));

describe("HeaderButton", () => {
  afterEach(() => {
    mockScheme = "light";
  });

  it("is a 44 round button with its icon", async () => {
    const onPress = jest.fn();
    const view = await render(
      <HeaderButton icon="arrow-left" onPress={onPress} accessibilityLabel="Back" testID="back" />,
    );
    const button = view.getByRole("button", { name: "Back" });
    expect(button).toHaveStyle({
      width: HEADER_BUTTON_SIZE,
      height: HEADER_BUTTON_SIZE,
      borderRadius: HEADER_BUTTON_SIZE / 2,
    });
    expect(view.getByTestId("back-icon").props.name).toBe("arrow-left");
    await fireEvent.press(button);
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  it("shows a spinner and ignores presses while busy", async () => {
    const onPress = jest.fn();
    const view = await render(
      <HeaderButton icon="share" variant="media" busy onPress={onPress} accessibilityLabel="Share" testID="share" />,
    );
    const button = view.getByRole("button", { name: "Share" });
    expect(button.props.accessibilityState).toEqual({ disabled: true, busy: true });
    expect(view.getByTestId("share-busy")).toBeTruthy();
    expect(view.queryByTestId("share-icon")).toBeNull();
    await fireEvent.press(button);
    expect(onPress).not.toHaveBeenCalled();
  });

  it("groups plain buttons in one pill", async () => {
    const view = await render(
      <HeaderButtonGroup testID="group">
        <HeaderButton variant="plain" icon="edit" onPress={jest.fn()} accessibilityLabel="New chat" />
        <HeaderButton variant="plain" icon="more-vertical" onPress={jest.fn()} accessibilityLabel="More" />
      </HeaderButtonGroup>,
    );
    expect(view.getByTestId("group")).toHaveStyle({ borderRadius: HEADER_BUTTON_SIZE / 2 });
    expect(view.getAllByRole("button")).toHaveLength(2);
  });

  // The owner, 2026-12-14: the chat's page is tinted and its header's controls white; dark
  // keeps the kit's opaque grey well, so reply text scrolling under the header never shows through.
  it.each([
    ["light", lightTheme.elevated],
    ["dark", darkTheme.control],
  ] as const)("draws the raised well and the group's pill opaque (%s)", async (scheme, plate) => {
    mockScheme = scheme;
    const view = await render(
      <>
        <HeaderButton variant="raised" icon="menu" onPress={jest.fn()} accessibilityLabel="Menu" />
        <HeaderButtonGroup testID="group">
          <HeaderButton variant="plain" icon="edit" onPress={jest.fn()} accessibilityLabel="New chat" />
        </HeaderButtonGroup>
      </>,
    );
    expect(view.getByRole("button", { name: "Menu" })).toHaveStyle({ backgroundColor: plate });
    expect(view.getByTestId("group")).toHaveStyle({ backgroundColor: plate });
    expect(plate).toMatch(/^#[0-9A-F]{6}$/i);
  });

  it("keeps the grey plate for back and close, which sit on white sheets too", async () => {
    const view = await render(<HeaderButton icon="close" onPress={jest.fn()} accessibilityLabel="Close" />);
    expect(view.getByRole("button", { name: "Close" })).toHaveStyle({ backgroundColor: lightTheme.control });
  });
});
