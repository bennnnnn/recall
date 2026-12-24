import type { ReactNode } from "react";
import { Alert } from "react-native";
import { act, fireEvent, render, waitFor } from "@testing-library/react-native";

import SettingsScreen from "@/features/account/screens/SettingsScreen";
import { NavigationActionsProvider } from "@/contexts/NavigationActions";
import { getNotificationPermissionGranted } from "@/features/notifications/model/pushNotifications";

declare const __dirname: string;

const mockPush = jest.fn();
const mockReplace = jest.fn();
const mockSetPreference = jest.fn();
const mockSetAccent = jest.fn();
const mockUpdateUser = jest.fn();
const mockSignOut = jest.fn();
let mockIsPro = true;
const mockFocus = { again: () => {} };

jest.mock("expo-router", () => {
  const React = jest.requireActual<typeof import("react")>("react");
  return {
    Redirect: () => null,
    router: { push: (...args: unknown[]) => mockPush(...args) },
    useRouter: () => ({ push: mockPush, replace: mockReplace }),
    // Focus runs the effect; `mockFocus.again` blurs the screen and focuses it again.
    useFocusEffect: (cb: () => (() => void) | void) => React.useEffect(() => {
      let cleanup = cb();
      mockFocus.again = () => {
        cleanup?.();
        cleanup = cb();
      };
      return () => cleanup?.();
    }, [cb]),
  };
});
let mockPushKinds: Record<string, boolean> = {};
let mockValidated = true;
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({
    token: "tok",
    profileValidated: mockValidated,
    user: {
      id: "22222222-2222-4222-8222-222222222222",
      name: "bini",
      email: "dev@recall.local",
      age: 54,
      country: "Ethiopia",
      job: "Ethiopia",
      locale: "en",
      memory_enabled: true,
      push_notifications_enabled: true,
      ...mockPushKinds,
      sign_in_provider: "google",
      reply_voice: null,
      reply_voice_heard: "am_michael",
      plan: mockIsPro ? "pro" : "free",
    },
    signOut: mockSignOut,
    updateUser: mockUpdateUser,
  }),
}));
jest.mock("@/hooks/useModels", () => ({
  useModels: () => ({
    isPaid: mockIsPro,
    autoEnabled: false,
    modelEnabledSet: new Set(["free-chat"]),
  }),
}));
jest.mock("@/contexts/AppearanceContext", () => ({
  useAppearance: () => ({ preference: "system", setPreference: mockSetPreference }),
  useAccent: () => ({ accent: "indigo", setAccent: mockSetAccent }),
}));
jest.mock("@/features/account/hooks/useUsage", () => ({
  useUsage: () => ({
    usage: { date: "2026-10-14", daily_limit: 100, remaining: 80 },
  }),
}));
jest.mock("@/features/notifications/model/pushNotifications", () => ({
  getNotificationPermissionGranted: jest.fn(async () => true),
}));
jest.mock("@/contexts/actionFeedbackCore", () => ({
  useActionFeedbackOptional: () => null,
}));
jest.mock("@/features/billing/components/UpgradeSheet", () => ({
  UpgradeSheet: () => null,
}));
jest.mock("@/lib/config", () => ({ getApiUrl: () => "https://api.recall.test" }));
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));
jest.mock("@/ui/overlay/Sheet", () => {
  const { View: RNView } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    Sheet: ({ children, visible }: { children: ReactNode; visible: boolean }) =>
      visible ? <RNView>{children}</RNView> : null,
  };
});

function confirmLastAlert() {
  const buttons = (Alert.alert as jest.Mock).mock.calls.at(-1)[2];
  return buttons.find((button: { style?: string }) => button.style === "destructive").onPress;
}

describe("settings home", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockIsPro = true;
    mockUpdateUser.mockResolvedValue(undefined);
    mockSetPreference.mockResolvedValue(undefined);
    mockSetAccent.mockResolvedValue(undefined);
    mockSignOut.mockResolvedValue(undefined);
    jest.spyOn(Alert, "alert").mockImplementation(() => {});
  });

  it("shows the account in one group without the profile fields or restore", async () => {
    const { queryByText, getByText } = await render(<SettingsScreen />);
    // Capitalised as Home greets it; the account stores "bini".
    expect(getByText("Bini")).toBeTruthy();
    expect(getByText("dev@recall.local")).toBeTruthy();
    // The email says who is signed in; how they signed in is not repeated under it.
    expect(queryByText("settings.signed_in_with")).toBeNull();
    expect(getByText("settings.manage_subscription")).toBeTruthy();
    // Pro has no Usage row (owner, 2026-12-06).
    expect(queryByText("settings.usage_group")).toBeNull();
    expect(queryByText("settings.restore_purchases")).toBeNull();
    expect(queryByText("settings.sign_in_method")).toBeNull();
    expect(queryByText("settings.age_label")).toBeNull();
    expect(queryByText("settings.job_label")).toBeNull();
  });

  it("opens the Profile page from the avatar", async () => {
    const { getByLabelText, queryByTestId } = await render(<SettingsScreen />);
    await fireEvent.press(getByLabelText("settings.profile"));
    expect(mockPush).toHaveBeenCalledWith("/settings/profile");
    expect(queryByTestId("settings-profile-sheet")).toBeNull();
  });

  it.each([
    ["settings.personalization", "/settings/preferences"],
    ["settings.model", "/settings/models"],
    ["settings.voice", "/settings/voice"],
    ["settings.notifications", "/settings/notifications"],
    ["settings.data_controls", "/settings/data-controls"],
    ["settings.help", "/settings/help"],
    ["settings.about", "/settings/about"],
  ])("%s opens %s", async (title, href) => {
    const { getByText } = await render(<SettingsScreen />);
    await fireEvent.press(getByText(title));
    expect(mockPush).toHaveBeenCalledWith(href);
  });

  it("reads the notification permission once per visit", async () => {
    const { findByLabelText } = await render(<SettingsScreen />);
    await findByLabelText("settings.notifications, settings.on");
    expect(getNotificationPermissionGranted).toHaveBeenCalledTimes(1);
  });

  it.each([[true, "settings.on"], [false, "settings.off"]])("says notifications are on while any kind is (%s)", async (suggestions, value) => {
    mockPushKinds = {
      push_reminders_enabled: false, push_answers_enabled: false, push_suggestions_enabled: suggestions,
    };
    const { findByLabelText } = await render(<SettingsScreen />);
    await findByLabelText(`settings.notifications, ${value}`);
    mockPushKinds = {};
  });

  it("says neither on nor off for notifications until the server's profile is in", async () => {
    mockValidated = false;
    const { queryByLabelText, getByText } = await render(<SettingsScreen />);
    await act(async () => {});
    expect(getByText("settings.notifications")).toBeTruthy();
    expect(queryByLabelText(/^settings\.notifications, /)).toBeNull();
    mockValidated = true;
  });

  // Review of #3163: a read from the last visit landing late must not overwrite this visit's answer.
  it("keeps this visit's notification permission over a late read from the last one", async () => {
    let grantEarlier!: (granted: boolean) => void;
    jest.mocked(getNotificationPermissionGranted)
      .mockReturnValueOnce(new Promise((done) => { grantEarlier = done; }))
      .mockResolvedValueOnce(false);
    const { findByLabelText, getByLabelText } = await render(<SettingsScreen />);
    await act(async () => mockFocus.again());
    await findByLabelText("settings.notifications, settings.off");
    await act(async () => grantEarlier(true));
    expect(getByLabelText("settings.notifications, settings.off")).toBeTruthy();
  });

  it("opens a page once for a double tap", async () => {
    const { getByText, getByLabelText } = await render(<SettingsScreen />);
    await fireEvent.press(getByText("settings.personalization"));
    await fireEvent.press(getByText("settings.personalization"));
    expect(mockPush).toHaveBeenCalledTimes(1);
    mockPush.mockClear();
    await fireEvent.press(getByLabelText("settings.profile"));
    await fireEvent.press(getByLabelText("settings.profile"));
    expect(mockPush).toHaveBeenCalledTimes(1);
  });

  // Review of #3163: inside the app's one navigation scope every row shares a claim, so two
  // different rows tapped together open one page.
  it("opens one page when two rows are tapped together", async () => {
    const { getByText, getByLabelText } = await render(
      <NavigationActionsProvider path="/settings"><SettingsScreen /></NavigationActionsProvider>,
    );
    await fireEvent.press(getByText("settings.personalization"));
    await fireEvent.press(getByLabelText("settings.profile"));
    expect(mockPush).toHaveBeenCalledTimes(1);
  });

  it("is under the app's one navigation scope", () => {
    const { readFileSync } = jest.requireActual<{ readFileSync(path: string, encoding: "utf8"): string }>("node:fs");
    const layout = readFileSync(`${__dirname}/../../../../app/_layout.tsx`, "utf8");
    expect(layout).toMatch(/<NavigationActionsProvider path=\{usePathname\(\)\}>/);
    const scoped = layout.slice(layout.indexOf("<NavigationScope>"), layout.indexOf("</NavigationScope>"));
    for (const child of ["<PushNotificationBootstrap />", "<OpenedDocumentBootstrap />", "<RootNavigator />"]) {
      expect(scoped).toContain(child);
    }
  });

  it("shows the reply voice, the one Listen plays, on the Voice row", async () => {
    const { getByText } = await render(<SettingsScreen />);
    expect(getByText("Michael")).toBeTruthy();
  });

  it("changes the language from a menu on the main page", async () => {
    const { getByText, getByLabelText, queryByTestId } = await render(<SettingsScreen />);
    await fireEvent.press(getByText("settings.language"));
    expect(queryByTestId("select-menu")).toBeTruthy();
    await fireEvent.press(getByLabelText("Español"));
    await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({ locale: "es" }));
    expect(mockPush).not.toHaveBeenCalled();
  });

  it("keeps haptics under Personalization, not on the home page", async () => {
    const { queryByRole } = await render(<SettingsScreen />);
    expect(queryByRole("switch", { name: "settings.haptics" })).toBeNull();
  });

  it("asks before signing out", async () => {
    const { getByText } = await render(<SettingsScreen />);
    await fireEvent.press(getByText("settings.sign_out"));
    expect(mockSignOut).not.toHaveBeenCalled();
    await act(async () => { confirmLastAlert()(); });
    await waitFor(() => expect(mockSignOut).toHaveBeenCalledTimes(1));
    expect(mockReplace).toHaveBeenCalledWith("/login");
  });

  it("opens and selects Appearance without navigating to another page", async () => {
    const { getByText, getByLabelText, queryByTestId } = await render(<SettingsScreen />);
    expect(queryByTestId("select-menu")).toBeNull();

    await fireEvent.press(getByText("settings.appearance"));
    expect(queryByTestId("select-menu")).toBeTruthy();
    expect(getByLabelText("settings.appearance_system").props.accessibilityState.checked).toBe(true);
    await fireEvent.press(getByLabelText("settings.appearance_dark"));

    expect(mockSetPreference).toHaveBeenCalledWith("dark");
    expect(queryByTestId("select-menu")).toBeNull();
    expect(mockPush).not.toHaveBeenCalled();
  });

  it("opens Accent color with a swatch per preset and applies the pick", async () => {
    const { getByText, getByLabelText, queryByTestId } = await render(<SettingsScreen />);
    await fireEvent.press(getByText("settings.accent"));
    expect(queryByTestId("select-menu")).toBeTruthy();
    expect(getByLabelText("settings.accent_indigo").props.accessibilityState.checked).toBe(true);
    await fireEvent.press(getByLabelText("settings.accent_ocean"));

    expect(mockSetAccent).toHaveBeenCalledWith("ocean");
    expect(queryByTestId("select-menu")).toBeNull();
    expect(mockPush).not.toHaveBeenCalled();
  });

  it("closes Appearance when choosing the current option", async () => {
    const { getByText, getByLabelText, queryByTestId } = await render(<SettingsScreen />);
    await fireEvent.press(getByText("settings.appearance"));
    await fireEvent.press(getByLabelText("settings.appearance_system"));

    expect(mockSetPreference).not.toHaveBeenCalled();
    expect(queryByTestId("select-menu")).toBeNull();
    expect(mockPush).not.toHaveBeenCalled();
  });

  it("offers the upgrade on a free plan", async () => {
    mockIsPro = false;
    const { getByText, queryByText } = await render(<SettingsScreen />);
    expect(getByText("plans.free")).toBeTruthy();
    expect(queryByText("settings.manage_subscription")).toBeNull();
    expect(getByText("settings.usage_group")).toBeTruthy();
  });

  // The owner, 2026-12-06: Usage is for Free, to see what is left today; Pro has no row.
  it("opens Usage on a free plan only", async () => {
    mockIsPro = false;
    const free = await render(<SettingsScreen />);
    await fireEvent.press(free.getByText("settings.usage_group"));
    expect(mockPush).toHaveBeenCalledWith("/settings/usage");
    free.unmount();

    mockIsPro = true;
    const pro = await render(<SettingsScreen />);
    expect(pro.queryByText("settings.usage_group")).toBeNull();
  });
});
