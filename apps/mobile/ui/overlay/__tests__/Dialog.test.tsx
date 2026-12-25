import { Dimensions, Keyboard, Platform, StyleSheet, Text, type KeyboardEvent } from "react-native";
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

describe("Dialog on a short window", () => {
  const { width, height } = Dimensions.get("window");
  const resize = (next: number) => Dimensions.set({ window: { width, height: next, scale: 2, fontScale: 1 } });
  afterEach(() => act(async () => resize(height)));

  it("scrolls what is between its title and its buttons, so both stay in reach", async () => {
    const view = await render(
      <Dialog visible title="Chats" actions={[{ label: "Close" }]} onClose={jest.fn()}><Text>October</Text></Dialog>,
    );
    expect(view.queryByTestId("app-dialog-scroll")).toBeNull();
    await act(async () => resize(568));
    const middle = within(view.getByTestId("app-dialog-scroll"));
    expect(middle.getByText("October")).toBeTruthy();
    expect(middle.queryByText("Close")).toBeNull();
    expect(middle.queryByText("Chats")).toBeNull();
    expect(view.getByText("Close")).toBeTruthy();
  });
});
