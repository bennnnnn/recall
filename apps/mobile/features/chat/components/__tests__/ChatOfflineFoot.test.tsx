import { render } from "@testing-library/react-native";
import { AccessibilityInfo, Platform } from "react-native";

import { ChatOfflineFoot } from "@/features/chat/components/ChatOfflineFoot";

jest.mock("@/ui/icons/Icon", () => ({ Icon: () => null }));
jest.mock("@/features/chat/components/UserMessageContent", () => ({ UserMessageContent: () => null }));
jest.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string) => ({ "chat.delivery_checking": "Checking message status…" })[key] ?? key,
  }),
}));
jest.mock("@/lib/theme/colors", () => ({
  useTheme: () => ({ text: "#111", textSecondary: "#666", surface: "#fff", border: "#ddd" }),
}));

afterEach(() => jest.restoreAllMocks());

it("shows a delivery status line, with no card, and speaks it to VoiceOver", async () => {
  jest.replaceProperty(Platform, "OS", "ios");
  const announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility").mockImplementation(() => undefined);
  announce.mockClear();
  const view = await render(
    <ChatOfflineFoot foot={{ statusKey: "chat.delivery_checking", cardKey: null, checking: true, onRetry: jest.fn() }} />,
  );
  expect(view.getByText("Checking message status…")).toBeTruthy();
  expect(view.queryByTestId("chat-offline-card")).toBeNull();
  expect(announce).toHaveBeenCalledWith("Checking message status…");
  await view.unmount();
});

it("says nothing when there is no status", async () => {
  jest.replaceProperty(Platform, "OS", "ios");
  const announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility").mockImplementation(() => undefined);
  announce.mockClear();
  await render(<ChatOfflineFoot foot={{ cardKey: null, checking: false, onRetry: jest.fn() }} />);
  expect(announce).not.toHaveBeenCalled();
});
