import { AccessibilityInfo, Platform } from "react-native";
import { render } from "@testing-library/react-native";

import { DrawerProvider } from "@/contexts/DrawerContext";
import { ChatConnectionNotice } from "@/features/chat/components/ChatConnectionNotice";
import { DYNAMIC_TYPE_MAX } from "@/lib/theme/type";

let mockStatus = "online";
let mockFocused = true;
jest.mock("@/contexts/NetworkContext", () => ({ useNetwork: () => ({ status: mockStatus }) }));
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

  // The owner, 2026-12-14: a lost connection is said in the chat's body, never in the composer.
  it.each([
    ["api_unreachable", "common.api_unreachable"],
    ["no_internet", "common.no_internet"],
  ])("says %s in the chat's body", async (status, key) => {
    mockStatus = status;
    const { getByTestId } = await render(<ChatConnectionNotice top={100} />);
    expect(getByTestId("chat-connection-notice").props.children).toBe(key);
    expect(announce).toHaveBeenCalledWith(key);
  });

  it("shows nothing online", async () => {
    mockStatus = "online";
    const { queryByTestId } = await render(<ChatConnectionNotice top={100} />);
    expect(queryByTestId("chat-connection-notice")).toBeNull();
    expect(announce).not.toHaveBeenCalled();
  });

  // Its room under the header is fixed (`connectionNoticeSpace`): the line never outgrows it.
  it("keeps to one line that stops growing at the capped text size", async () => {
    mockStatus = "no_internet";
    const { getByTestId } = await render(<ChatConnectionNotice top={100} />);
    const line = getByTestId("chat-connection-notice");
    expect(line.props.numberOfLines).toBe(1);
    expect(line.props.maxFontSizeMultiplier).toBe(DYNAMIC_TYPE_MAX);
  });

  // The chat stays mounted under Settings, Memory, To-do and Library, and under the drawer.
  it.each([
    ["another screen covers the chat", false, false],
    ["the drawer is open", true, true],
  ])("tells VoiceOver nothing while %s", async (_name, focused, drawerOpen) => {
    mockStatus = "no_internet";
    mockFocused = focused;
    const { getByTestId } = await render(
      <DrawerProvider isOpen={drawerOpen}>
        <ChatConnectionNotice top={100} />
      </DrawerProvider>,
    );
    expect(getByTestId("chat-connection-notice")).toBeTruthy();
    expect(announce).not.toHaveBeenCalled();
  });
});
