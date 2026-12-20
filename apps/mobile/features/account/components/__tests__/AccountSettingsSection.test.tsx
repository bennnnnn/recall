import { Linking } from "react-native";
import { act, fireEvent, render } from "@testing-library/react-native";

import { AccountSettingsSection } from "@/features/account/components/AccountSettingsSection";

let mockUser: { email: string; plan: string; features?: string[] } = {
  email: "a@b.c",
  plan: "free",
};
let mockUpgradeVisible = false;
let mockUsage: { daily_limit: number; remaining: number } | null = null;

jest.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) =>
      options ? `${key} ${JSON.stringify(options)}` : key,
  }),
}));
jest.mock("expo-router", () => ({ Redirect: () => null, useFocusEffect: () => {}, router: { push: jest.fn() } }));
jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ user: mockUser, token: "tok" }) }));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/features/account/hooks/useUsage", () => ({ useUsage: () => ({ usage: mockUsage }) }));
let mockStorage: { usedBytes: number; limitBytes: number } | null = null;
jest.mock("@/features/account/hooks/useLibraryStorage", () => ({
  useLibraryStorage: () => mockStorage,
}));
jest.mock("@/features/billing/components/UpgradeSheet", () => ({
  UpgradeSheet: ({ visible }: { visible: boolean }) => {
    mockUpgradeVisible = visible;
    return null;
  },
}));

const mockManagementUrl = jest.fn(async (): Promise<string | null> => null);
// Customer Center cannot open by default (Expo Go, no store): the store's page opens instead.
const mockPresentCustomerCenter = jest.fn(async (): Promise<boolean> => false);
jest.mock("@/features/billing/model/purchases", () => ({
  isPurchasesConfigured: () => true,
  presentCustomerCenter: () => mockPresentCustomerCenter(),
  subscriptionManagementUrl: () => mockManagementUrl(),
}));

const PAID = ["all_models", "image_generation", "speech_transcription", "speech_tts"];

beforeEach(() => {
  mockPresentCustomerCenter.mockClear();
  mockUpgradeVisible = false;
  mockStorage = null;
  mockUsage = null;
});

it("free: names the plan and opens the plans sheet", async () => {
  mockUser = { email: "a@b.c", plan: "free", features: ["image_generation"] };
  const screen = await render(<AccountSettingsSection />);
  expect(screen.getByText("plans.free")).toBeOnTheScreen();
  expect(screen.getByText(/upgrade\.subscribe_plan.*upgrade\.restore/)).toBeOnTheScreen();
  expect(screen.queryByText(/settings\.live_talk_minutes_left/)).toBeNull();
  await fireEvent.press(screen.getByText("plans.free"));
  expect(mockUpgradeVisible).toBe(true);
});

it("paid: the plan is named on its own row, and Manage subscription is a row of its own", async () => {
  const openURL = jest.spyOn(Linking, "openURL").mockResolvedValue(undefined);
  mockUser = { email: "a@b.c", plan: "pro", features: [...PAID, "live_talk"] };
  const screen = await render(<AccountSettingsSection />);
  // The email row says who is signed in; how they signed in is not repeated under it.
  expect(screen.queryByText(/settings\.signed_in_with/)).toBeNull();
  // Tapping the plan opens nothing; the store opens from its own row.
  await fireEvent.press(screen.getByText("plans.pro"));
  expect(openURL).not.toHaveBeenCalled();
  await fireEvent.press(screen.getByText("settings.manage_subscription"));
  await act(async () => {});
  expect(openURL).toHaveBeenCalledTimes(1);
  openURL.mockRestore();
});

it.each([
  // A plan bought on Android is managed in Google Play, even from an iPhone.
  ["the page of the store that billed it", "https://play.google.com/store/account/subscriptions", "https://play.google.com/store/account/subscriptions"],
  ["this platform's page when the store names none", null, "https://apps.apple.com/account/subscriptions"],
])("Manage subscription opens %s", async (_case, managementUrl, opened) => {
  const openURL = jest.spyOn(Linking, "openURL").mockResolvedValue(undefined);
  mockManagementUrl.mockResolvedValueOnce(managementUrl);
  mockUser = { email: "a@b.c", plan: "pro", features: [...PAID] };
  const screen = await render(<AccountSettingsSection />);
  await fireEvent.press(screen.getByText("settings.manage_subscription"));
  await act(async () => {});
  expect(openURL).toHaveBeenCalledWith(opened);
  openURL.mockRestore();
});

it("Manage subscription opens RevenueCat's Customer Center, and no store page beside it", async () => {
  const openURL = jest.spyOn(Linking, "openURL").mockResolvedValue(undefined);
  mockPresentCustomerCenter.mockResolvedValueOnce(true);
  mockUser = { email: "a@b.c", plan: "pro", features: [...PAID] };
  const screen = await render(<AccountSettingsSection />);
  await fireEvent.press(screen.getByText("settings.manage_subscription"));
  await act(async () => {});
  expect(mockPresentCustomerCenter).toHaveBeenCalledTimes(1);
  expect(openURL).not.toHaveBeenCalled();
  openURL.mockRestore();
});

// Usage is for Free, to see what is left today; Pro has no row (owner, 2026-12-06).
it("Pro: no usage row", async () => {
  mockUser = { email: "a@b.c", plan: "pro", features: [...PAID, "live_talk"] };
  const screen = await render(<AccountSettingsSection />);
  expect(screen.getByText("plans.pro")).toBeOnTheScreen();
  expect(screen.queryByText("settings.usage_group")).toBeNull();
  expect(screen.queryByText(/settings\.live_talk_minutes_left/)).toBeNull();
});

it("Storage says what Library keeps of the plan's total, and opens Library", async () => {
  const { router } = jest.requireMock("expo-router") as { router: { push: jest.Mock } };
  mockUser = { email: "a@b.c", plan: "free", features: ["image_generation"] };
  mockStorage = { usedBytes: 123 * 1024 ** 2, limitBytes: 400 * 1024 ** 2 };
  const screen = await render(<AccountSettingsSection />);
  expect(screen.getByText(/settings\.storage_value/)).toBeOnTheScreen();
  await fireEvent.press(screen.getByText("settings.storage"));
  expect(router.push).toHaveBeenCalledWith("/gallery");
});

it("Storage shows no number before the server answers", async () => {
  mockUser = { email: "a@b.c", plan: "pro", features: [...PAID] };
  const screen = await render(<AccountSettingsSection />);
  expect(screen.getByText("settings.storage")).toBeOnTheScreen();
  expect(screen.queryByText(/settings\.storage_value/)).toBeNull();
});

it.each([[10, "settings.usage_low"], [0, "settings.usage_exhausted_paid"]] as const)(
  "warns a paid user at %i remaining without showing a daily count",
  async (remaining, label) => {
    mockUser = { email: "a@b.c", plan: "pro", features: PAID };
    mockUsage = { daily_limit: 100, remaining };
    const view = await render(<AccountSettingsSection />);
    expect(view.getByText(label)).toBeTruthy();
    expect(view.queryByText("settings.usage_group")).toBeNull();
  },
);
