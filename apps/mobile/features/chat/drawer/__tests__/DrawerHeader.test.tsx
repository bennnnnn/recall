import { StyleSheet } from "react-native";
import { fireEvent, render } from "@testing-library/react-native";

import { DrawerHeader } from "@/features/chat/drawer/DrawerHeader";
import { makeConversationListStyles } from "@/features/chat/drawer/conversationListStyles";
import { darkTheme, lightTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";

jest.mock("@/lib/haptics", () => ({ tap: jest.fn() }));

const props = {
  styles: makeConversationListStyles(lightTheme),
  theme: lightTheme,
  paddingTop: 0,
  onNewChat: jest.fn(),
};

beforeEach(() => jest.clearAllMocks());

// The owner's layout (2026-12-05): the word "Recall" at the top left, New chat at the top right.
it("shows the word Recall and a New chat button that starts a new chat", async () => {
  const view = await render(<DrawerHeader {...props} />);

  expect(view.getByRole("header", { name: "app.name" })).toBeTruthy();
  await fireEvent.press(view.getByRole("button", { name: "chat.new_chat" }));
  expect(props.onNewChat).toHaveBeenCalledTimes(1);
});

it("has no search control", async () => {
  const view = await render(<DrawerHeader {...props} />);

  expect(view.queryByRole("search")).toBeNull();
  expect(view.getAllByRole("button")).toHaveLength(1);
});

it.each([
  ["light", lightTheme],
  ["dark", darkTheme],
])("draws the wordmark in the headings' face and the text ink (%s)", async (_scheme, theme) => {
  const view = await render(
    <DrawerHeader {...props} theme={theme} styles={makeConversationListStyles(theme)} />,
  );
  expect(StyleSheet.flatten(view.getByText("app.name").props.style)).toMatchObject({
    fontSize: Type.title.fontSize,
    fontWeight: Weight.bold.fontWeight,
    color: theme.text,
  });
});

it("holds Cancel, the count and Select all while selecting, in place of the brand bar", async () => {
  const onExitSelection = jest.fn();
  const onSelectAll = jest.fn();
  const view = await render(
    <DrawerHeader
      {...props}
      selectionMode
      selectedCount={2}
      onExitSelection={onExitSelection}
      onSelectAll={onSelectAll}
    />,
  );

  expect(view.queryByText("app.name")).toBeNull();
  expect(view.queryByRole("button", { name: "chat.new_chat" })).toBeNull();
  await fireEvent.press(view.getByRole("button", { name: "common.cancel" }));
  await fireEvent.press(view.getByRole("button", { name: "drawer.select_all" }));
  expect(onExitSelection).toHaveBeenCalledTimes(1);
  expect(onSelectAll).toHaveBeenCalledTimes(1);
});

// The owner (2026-11-11): titles scrolling up show through the top, dimmed by its fade.
it("lets the titles show through, under the fade", async () => {
  const view = await render(<DrawerHeader {...props} />);
  const root = view.toJSON() as unknown as { props: { style: Parameters<typeof StyleSheet.flatten>[0] } };
  expect(StyleSheet.flatten(root.props.style)).toMatchObject({ backgroundColor: "transparent" });
});
