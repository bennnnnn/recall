import { StyleSheet } from "react-native";
import { fireEvent, render } from "@testing-library/react-native";

import { ChatHeader } from "@/features/chat/components/ChatHeader";
import { onAppEvent } from "@/lib/appEvents";
import { lightTheme as mockLightTheme } from "@/lib/theme/colors";

const mockBack = jest.fn();
const mockReplace = jest.fn();
let mockReturnTo: string | undefined;

jest.mock("expo-router", () => ({
  useLocalSearchParams: () => ({ returnTo: mockReturnTo }),
  useRouter: () => ({
    back: mockBack,
    canGoBack: () => true,
    replace: mockReplace,
  }),
}));

jest.mock("@/lib/theme/colors", () => ({
  ...jest.requireActual("@/lib/theme/colors"),
  useTheme: () => mockLightTheme,
}));

jest.mock("@/lib/haptics", () => ({
  tap: jest.fn(),
}));

jest.mock("expo-linear-gradient", () => {
  const { View } = jest.requireActual("react-native") as typeof import("react-native");
  return { LinearGradient: View };
});

const props = {
  paddingTop: 47,
  minimumHeight: 96,
  onHeightChange: jest.fn(),
  menuOverlayOpen: false,
  headerTitleLabel: "Trip",
  titleGenerating: false,
  chatTitle: "Trip",
  hasMessages: true,
  onOpenDrawer: jest.fn(),
  onNewChat: jest.fn(),
  onOpenMenu: jest.fn(),
};

describe("ChatHeader", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockReturnTo = undefined;
  });

  it("opens the drawer from home chat", async () => {
    const onOpenDrawer = jest.fn();
    const { getByLabelText } = await render(
      <ChatHeader {...props} onOpenDrawer={onOpenDrawer} />,
    );

    await fireEvent.press(getByLabelText("chat.open_drawer_a11y"));
    expect(onOpenDrawer).toHaveBeenCalled();
    expect(mockBack).not.toHaveBeenCalled();
  });

  it("starts a new chat and says so", async () => {
    const tapped = jest.fn();
    const stop = onAppEvent("newChatTapped", tapped);
    const { getByLabelText } = await render(<ChatHeader {...props} />);
    await fireEvent.press(getByLabelText("chat.new_chat"));
    stop();
    expect(props.onNewChat).toHaveBeenCalledTimes(1);
    expect(tapped).toHaveBeenCalledTimes(1);
  });

  // The owner, 2026-12-14: on the chat's tinted page the drawer button is a white well, as
  // its new chat + ⋮ pill is, not the grey plate back and close keep.
  it("raises the drawer button and the new chat + ⋮ pill off the page", async () => {
    const { getByTestId } = await render(<ChatHeader {...props} />);
    expect(getByTestId("chat-header-leading")).toHaveStyle({ backgroundColor: mockLightTheme.elevated });
    expect(getByTestId("chat-header-actions")).toHaveStyle({ backgroundColor: mockLightTheme.elevated });
  });

  it("gives the chat's title the header role", async () => {
    const { getByRole } = await render(<ChatHeader {...props} />);
    expect(getByRole("header", { name: "Trip" })).toBeOnTheScreen();
  });

  it("does not show a reminder bell", async () => {
    const { queryByLabelText } = await render(<ChatHeader {...props} />);
    expect(queryByLabelText("reminders.badge_accessibility")).toBeNull();
  });

  // Library and a memory fact open the chat in the one chat screen (router.dismissTo), so
  // the header always opens the drawer: a second chat screen with a Back over them shared
  // the first one's streaming slot (pre-launch review, 2026-11-27).
  it.each(["gallery", "memory"])("opens the drawer even with an old returnTo=%s link", async (from) => {
    mockReturnTo = from;
    const onOpenDrawer = jest.fn();
    const { getByLabelText, queryByLabelText } = await render(
      <ChatHeader {...props} onOpenDrawer={onOpenDrawer} />,
    );

    expect(queryByLabelText("common.back")).toBeNull();
    await fireEvent.press(getByLabelText("chat.open_drawer_a11y"));
    expect(onOpenDrawer).toHaveBeenCalled();
    expect(mockBack).not.toHaveBeenCalled();
  });

  it("uses a minimum height and reports a grown Dynamic Type layout once", async () => {
    const onHeightChange = jest.fn();
    const { getByTestId, getByText } = await render(
      <ChatHeader {...props} onHeightChange={onHeightChange} />,
    );
    const header = getByTestId("chat-header");

    expect(StyleSheet.flatten(header.props.style)).toMatchObject({
      minHeight: 96,
      paddingTop: 47,
    });
    expect(StyleSheet.flatten(getByText("Trip").props.style)).toMatchObject({
      fontSize: 17,
      fontWeight: "700",
      fontFamily: "System",
    });

    const layout = { nativeEvent: { layout: { x: 0, y: 0, width: 390, height: 118 } } };
    await fireEvent(header, "layout", layout);
    await fireEvent(header, "layout", layout);
    expect(onHeightChange).toHaveBeenCalledTimes(1);
    expect(onHeightChange).toHaveBeenCalledWith(118);
  });
});
