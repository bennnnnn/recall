import { Keyboard, Platform, StyleSheet, Text, type KeyboardEvent } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { act, render, within } from "@testing-library/react-native";

import { Space } from "@/lib/theme/space";
import { lightTheme as mockLightTheme } from "@/lib/theme/colors";

import { Dialog } from "../Dialog";

jest.mock("@/lib/theme/colors", () => ({
  ...jest.requireActual("@/lib/theme/colors"),
  useTheme: () => mockLightTheme,
}));

const NAV_BAR = 48;
type Listener = (event: KeyboardEvent) => void;
const listeners = new Map<string, Listener>();

describe("Dialog with a text field", () => {
  beforeEach(() => {
    jest.mocked(useSafeAreaInsets).mockReturnValue({ top: 0, left: 0, right: 0, bottom: NAV_BAR });
    listeners.clear();
    jest.spyOn(Keyboard, "addListener").mockImplementation(((name: string, listener: Listener) => {
      listeners.set(name, listener);
      return { remove: jest.fn() };
    }) as never);
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it("on Android lifts the card by the keyboard and the navigation bar it is measured above", async () => {
    jest.replaceProperty(Platform, "OS", "android");
    const view = await render(<Dialog visible avoidKeyboard title="Time" onClose={jest.fn()} />);
    const paddingBottom = () => StyleSheet.flatten(view.getByTestId("app-dialog-frame").props.style).paddingBottom;
    expect(paddingBottom()).toBe(Space.lg);

    await act(async () => {
      listeners.get("keyboardDidShow")?.({
        endCoordinates: { height: 252, screenX: 0, screenY: 0, width: 0 },
      } as KeyboardEvent);
    });
    expect(paddingBottom()).toBe(Space.lg + 252 + NAV_BAR);
  });
});

describe("Dialog taller than its window", () => {
  const open = (scrolls: boolean) => render(
    <Dialog visible scrolls={scrolls} title="Chats" actions={[{ label: "Close" }]} onClose={jest.fn()}><Text>October</Text></Dialog>,
  );

  it("stays within it when it scrolls, with its title and buttons outside the scroll", async () => {
    const view = await open(true);
    const scroll = view.getByTestId("app-dialog-scroll");
    const middle = within(scroll);
    expect(middle.getByText("October")).toBeTruthy();
    expect(middle.queryByText("Close")).toBeNull();
    expect(middle.queryByText("Chats")).toBeNull();
    // The card stops at its window's height, and the middle gives way to the rest.
    const card = view.getByTestId("app-dialog-frame").children[0] as unknown as { props: { style: object } };
    expect(StyleSheet.flatten(card.props.style)).toMatchObject({ maxHeight: "100%" });
    expect(StyleSheet.flatten(scroll.props.style)).toMatchObject({ flexGrow: 0, flexShrink: 1 });
  });

  it.each([[true, 24, NAV_BAR], [false, 0, 0]])("keeps clear of the status and navigation bars when it scrolls (%s)", async (scrolls, top, bottom) => {
    jest.mocked(useSafeAreaInsets).mockReturnValue({ top: 24, left: 0, right: 0, bottom: NAV_BAR });
    const view = await open(scrolls);
    expect(view.getByTestId("app-dialog-frame")).toHaveStyle({ paddingTop: Space.lg + top, paddingBottom: Space.lg + bottom });
  });

  it("is laid out as it is otherwise, never cut", async () => {
    const view = await open(false);
    expect(view.queryByTestId("app-dialog-scroll")).toBeNull();
    const card = view.getByTestId("app-dialog-frame").children[0] as unknown as { props: { style: object } };
    expect(StyleSheet.flatten(card.props.style)).not.toHaveProperty("maxHeight");
  });
});
