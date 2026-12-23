import { act, fireEvent, render, screen } from "@testing-library/react-native";
import { Linking, Platform, Text } from "react-native";

import { storeLinkFor, UnlessUpdateRequired, UpdateRequired } from "@/components/UpdateRequired";
import { noteUpdateRequired, resetUpdateRequiredForTest } from "@/lib/api/updateRequired";
import { markLaunchReady } from "@/lib/launchSplash";
import { reportFailure } from "@/lib/sentry";

jest.mock("expo-status-bar", () => ({ StatusBar: () => null }));
jest.mock("@/lib/launchSplash", () => ({ markLaunchReady: jest.fn() }));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));

const links = {
  appStore: "https://apps.apple.com/app/raylem/id1",
  playStore: "https://play.google.com/store/apps/details?id=com.raylem.app",
};

afterEach(() => {
  jest.restoreAllMocks();
  resetUpdateRequiredForTest();
});

it("draws the app until the API refuses this build, then only the update screen", async () => {
  await render(
    <UnlessUpdateRequired>
      <Text>the app</Text>
    </UnlessUpdateRequired>,
  );
  expect(screen.getByText("the app")).toBeTruthy();
  await act(async () => {
    noteUpdateRequired(
      JSON.stringify({ detail: { code: "update_required", message: "old", play_store_url: links.playStore } }),
    );
  });
  expect(screen.queryByText("the app")).toBeNull();
  expect(screen.getByTestId("update-required")).toBeTruthy();
});

it("sends each phone to its own store", () => {
  expect(storeLinkFor(links, "ios")).toBe(links.appStore);
  expect(storeLinkFor(links, "android")).toBe(links.playStore);
  expect(storeLinkFor({ appStore: null, playStore: links.playStore }, "ios")).toBeNull();
});

it("says only to update, with one button to the store", async () => {
  const open = jest.spyOn(Linking, "openURL").mockResolvedValue(undefined);
  await render(<UpdateRequired links={links} />);
  expect(screen.getByText("update_required.title")).toBeTruthy();
  expect(screen.getByText("update_required.body")).toBeTruthy();
  fireEvent.press(screen.getByText("update_required.action"));
  // The literal page, not storeLinkFor's answer: a swap of the stores would move both.
  expect(Platform.OS).toBe("ios");
  expect(open).toHaveBeenCalledWith(links.appStore);
  // The screens that restore the session are gone: the splash does not wait for them.
  expect(markLaunchReady).toHaveBeenCalledWith("session");
});

it("reports a store that would not open", async () => {
  const failure = new Error("no store app");
  jest.spyOn(Linking, "openURL").mockRejectedValue(failure);
  await render(<UpdateRequired links={links} />);
  fireEvent.press(screen.getByText("update_required.action"));
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(reportFailure).toHaveBeenCalledWith("update_required", failure);
});

it("shows no button when the refusal named no store page", async () => {
  await render(<UpdateRequired links={{ appStore: null, playStore: null }} />);
  expect(screen.getByText("update_required.title")).toBeTruthy();
  expect(screen.queryByText("update_required.action")).toBeNull();
});
