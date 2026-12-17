import { Platform, Share } from "react-native";

import { presentLinkShareSheet } from "@/lib/share/text";

jest.mock("react-native", () => ({
  Platform: { OS: "ios" },
  Share: {
    share: jest.fn(),
    sharedAction: "sharedAction",
    dismissedAction: "dismissedAction",
  },
}));

describe("link share sheet", () => {
  beforeEach(() => {
    Object.assign(Platform, { OS: "ios" });
    jest.mocked(Share.share).mockReset();
    jest.mocked(Share.share).mockResolvedValue({ action: Share.sharedAction, activityType: undefined });
  });

  it("shares a link on iOS as the one item, so Copy copies the link", async () => {
    await presentLinkShareSheet({ url: "https://recall.example/s/abc", title: "My chat" });
    expect(Share.share).toHaveBeenCalledWith(
      { url: "https://recall.example/s/abc" },
      { subject: "My chat" },
    );
  });

  it("puts a link under its title on Android, which has one text field", async () => {
    Object.assign(Platform, { OS: "android" });
    await presentLinkShareSheet({ url: "https://recall.example/s/abc", title: "My chat" });
    expect(Share.share).toHaveBeenCalledWith(
      { message: "My chat\nhttps://recall.example/s/abc", title: "My chat" },
      { dialogTitle: "My chat" },
    );
  });

  it("does not throw when the user dismisses the sheet", async () => {
    jest.mocked(Share.share).mockRejectedValueOnce(new Error("User did not share"));
    await expect(
      presentLinkShareSheet({ url: "https://recall.example/s/abc", title: "My chat" }),
    ).resolves.toBeUndefined();
  });
});
