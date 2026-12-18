import { AccessibilityInfo, Platform } from "react-native";
import { render } from "@testing-library/react-native";

import { DrawerProvider } from "@/contexts/DrawerContext";
import { ChatConnectionNotice } from "@/features/chat/components/ChatConnectionNotice";
import { DYNAMIC_TYPE_MAX } from "@/lib/theme/type";

let mockFocused = true;
jest.mock("expo-router", () => ({ useIsFocused: () => mockFocused }));

describe("ChatConnectionNotice", () => {
  const platform = Platform.OS;
  let announce: jest.SpyInstance;

  beforeEach(() => {
    mockFocused = true;
    Platform.OS = "ios";
    announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility").mockImplementation(() => undefined);
  });
  afterEach(() => {
    Platform.OS = platform;
    announce.mockRestore();
  });

  it.each(["common.api_unreachable", "common.no_internet"])("says %s", async (key) => {
    const { getByTestId } = await render(<ChatConnectionNotice lineKey={key} bottomOffset={100} />);
    expect(getByTestId("chat-connection-notice").props.children).toBe(key);
    expect(announce).toHaveBeenCalledWith(key);
  });

  it("keeps to one line that stops growing at the capped text size", async () => {
    const { getByTestId } = await render(<ChatConnectionNotice lineKey="common.no_internet" bottomOffset={100} />);
    const line = getByTestId("chat-connection-notice");
    expect(line.props.numberOfLines).toBe(1);
    expect(line.props.maxFontSizeMultiplier).toBe(DYNAMIC_TYPE_MAX);
  });

  // The chat stays mounted under Settings, Memory, To-do and Library, and under the drawer.
  it.each([
    ["another screen covers the chat", false, false],
    ["the drawer is open", true, true],
  ])("tells VoiceOver nothing while %s", async (_name, focused, drawerOpen) => {
    mockFocused = focused;
    const { getByTestId } = await render(
      <DrawerProvider isOpen={drawerOpen}>
        <ChatConnectionNotice lineKey="common.no_internet" bottomOffset={100} />
      </DrawerProvider>,
    );
    expect(getByTestId("chat-connection-notice")).toBeTruthy();
    expect(announce).not.toHaveBeenCalled();
  });
});
