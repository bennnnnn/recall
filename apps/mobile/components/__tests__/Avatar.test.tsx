import { act, render } from "@testing-library/react-native";

import { StyleSheet } from "react-native";

import { Avatar } from "@/components/Avatar";
import { darkTheme, lightTheme } from "@/lib/theme/colors";
import { AA, contrastRatio } from "@/lib/__tests__/support/contrast";

jest.mock("@/lib/config", () => ({ getApiUrl: () => "https://api.recall.test" }));

describe("profile photo loading", () => {
  it("authenticates an uploaded photo on Recall's API", async () => {
    const { getByTestId } = await render(
      <Avatar name="Bini" uri="/attachments/11111111-1111-4111-8111-111111111111/file" token="test-token" />,
    );
    expect(getByTestId("avatar-image").props.source).toEqual({
      uri: "https://api.recall.test/attachments/11111111-1111-4111-8111-111111111111/file",
      headers: { Authorization: "Bearer test-token" },
    });
  });

  it.each(["https://provider.test/photo.jpg", "file:///local-preview.jpg"])(
    "does not send account credentials to %s",
    async (uri) => {
      const { getByTestId } = await render(<Avatar name="Bini" uri={uri} token="test-token" />);
      expect(getByTestId("avatar-image").props.source).toEqual({ uri, headers: {} });
    },
  );
});

describe("a photo that will not load", () => {
  it("shows the initials instead of a blank circle", async () => {
    const view = await render(<Avatar name="Bini Mecuriaw" uri="https://provider.test/gone.jpg" />);
    await act(async () => {
      view.getByTestId("avatar-image").props.onError({ error: "404" });
    });
    expect(view.queryByTestId("avatar-image")).toBeNull();
    expect(view.getByText("BM")).toBeOnTheScreen();
  });
});

describe("the drawer's muted initials", () => {
  it("draws them on the quiet grey, not the accent", async () => {
    const view = await render(<Avatar name="Bini Mecuriaw" muted />);
    const circle = StyleSheet.flatten(view.getByTestId("avatar-initials").props.style);
    expect(circle.backgroundColor).toBe(lightTheme.avatarFill);
    expect(StyleSheet.flatten(view.getByText("BM").props.style).color).toBe(lightTheme.textSecondary);
  });

  it("keeps the accent circle by default", async () => {
    const view = await render(<Avatar name="Bini Mecuriaw" />);
    const circle = StyleSheet.flatten(view.getByTestId("avatar-initials").props.style);
    expect(circle.backgroundColor).toBe(lightTheme.primary);
  });

  it.each([
    ["light", lightTheme],
    ["dark", darkTheme],
  ])("reads at 4.5:1 or more in %s", (_scheme, colors) => {
    expect(contrastRatio(colors.textSecondary, colors.avatarFill)).toBeGreaterThanOrEqual(AA);
  });
});
