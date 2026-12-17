import { fireEvent, render } from "@testing-library/react-native";

import { ChatQuotaNudge } from "@/features/chat/components/ChatQuotaNudge";
import { makeChatScreenStyles } from "@/features/chat/components/chatScreenStyles";
import { lightTheme } from "@/lib/theme/colors";

jest.mock("@/ui/icons/Icon", () => ({ Icon: () => null }));

const styles = makeChatScreenStyles(lightTheme);

describe("ChatQuotaNudge", () => {
  it("offers the plans on Free, from the banner and its button", async () => {
    const onUpgrade = jest.fn();
    const view = await render(
      <ChatQuotaNudge styles={styles} theme={lightTheme} bottomOffset={0} label="3 messages left" onUpgrade={onUpgrade} onDismiss={jest.fn()} />,
    );
    // The banner itself, Upgrade and close.
    expect(view.getAllByRole("button")).toHaveLength(3);
    await fireEvent.press(view.getByText("chat.quota_nudge_cta"));
    expect(onUpgrade).toHaveBeenCalledTimes(1);
  });

  // The chat reserves the banner's height under its list, so the newest reply's actions stay reachable.
  it("reports its laid-out height", async () => {
    const onHeightChange = jest.fn();
    const view = await render(
      <ChatQuotaNudge styles={styles} theme={lightTheme} bottomOffset={0} label="3 messages left" onUpgrade={jest.fn()} onDismiss={jest.fn()} onHeightChange={onHeightChange} />,
    );
    await fireEvent(view.getByTestId("chat-quota-nudge"), "layout", { nativeEvent: { layout: { height: 44 } } });
    expect(onHeightChange).toHaveBeenCalledWith(44);
  });
});
