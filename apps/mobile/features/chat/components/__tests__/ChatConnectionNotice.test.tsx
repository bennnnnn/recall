import { render } from "@testing-library/react-native";

import { ChatConnectionNotice } from "@/features/chat/components/ChatConnectionNotice";

let mockStatus = "online";
jest.mock("@/contexts/NetworkContext", () => ({ useNetwork: () => ({ status: mockStatus }) }));

describe("ChatConnectionNotice", () => {
  // The owner, 2026-12-14: a lost connection is said in the chat's body, never in the composer.
  it.each([
    ["api_unreachable", "common.api_unreachable"],
    ["no_internet", "common.no_internet"],
  ])("says %s in the chat's body", async (status, key) => {
    mockStatus = status;
    const { getByTestId } = await render(<ChatConnectionNotice top={100} />);
    expect(getByTestId("chat-connection-notice").props.children).toBe(key);
  });

  it("shows nothing online", async () => {
    mockStatus = "online";
    const { queryByTestId } = await render(<ChatConnectionNotice top={100} />);
    expect(queryByTestId("chat-connection-notice")).toBeNull();
  });
});
