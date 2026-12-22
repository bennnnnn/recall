import { act, fireEvent, render } from "@testing-library/react-native";
import { AccessibilityInfo, Alert } from "react-native";

import SecuritySettingsScreen from "@/features/account/screens/SecuritySettingsScreen";

const mockListSessions = jest.fn();
const mockRevokeSession = jest.fn();
const mockDestructive = jest.fn();

jest.mock("@shopify/flash-list", () => {
  const React = jest.requireActual<typeof import("react")>("react");
  const { View } = jest.requireActual<typeof import("react-native")>("react-native");
  return {
    FlashList: ({
      data,
      renderItem,
      ListEmptyComponent,
      ListHeaderComponent,
      ListFooterComponent,
    }: {
      data: unknown[];
      renderItem: (info: { item: unknown; index: number }) => React.ReactNode;
      ListEmptyComponent?: React.ReactNode;
      ListHeaderComponent?: React.ReactNode;
      ListFooterComponent?: React.ReactNode;
    }) => (
      <View>
        {ListHeaderComponent}
        {data.length === 0 ? ListEmptyComponent : null}
        {data.map((item, index) => (
          <View key={index}>{renderItem({ item, index })}</View>
        ))}
        {ListFooterComponent}
      </View>
    ),
  };
});
jest.mock("expo-router", () => {
  const React = jest.requireActual<typeof import("react")>("react");
  return {
    Redirect: () => null,
    useRouter: () => ({ replace: jest.fn() }),
    useFocusEffect: (callback: () => void) => React.useEffect(callback, [callback]),
  };
});
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ token: "token", signOut: jest.fn() }),
}));
jest.mock("@/contexts/actionFeedbackCore", () => ({
  useActionFeedbackOptional: () => null,
}));
jest.mock("@/lib/api", () => ({
  api: {
    listSessions: (...args: unknown[]) => mockListSessions(...args),
    revokeSession: (...args: unknown[]) => mockRevokeSession(...args),
    logoutAll: jest.fn(),
  },
}));
jest.mock("@/lib/haptics", () => ({
  ...jest.requireActual("@/lib/haptics"),
  notifyDestructive: (...args: unknown[]) => mockDestructive(...args),
}));
jest.mock("@/lib/theme/colors", () => ({
  useTheme: () => ({
    bg: "#fff",
    settingsSurface: "#eee",
    border: "#ddd",
    primary: "#00f",
    text: "#111",
    textSecondary: "#555",
    textTertiary: "#777",
    danger: "#f00",
  }),
}));

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

beforeEach(() => {
  jest.clearAllMocks();
  mockListSessions.mockReset();
  mockRevokeSession.mockReset();
  jest.spyOn(Alert, "alert").mockImplementation(() => {});
});
afterEach(() => jest.restoreAllMocks());

it("replaces the initial security spinner with the shared settings skeleton", async () => {
  const pending = deferred<{
    sessions: {
      id: string;
      device_label: string;
      platform: string;
      created_at: string;
      last_seen_at: string;
      current: boolean;
    }[];
  }>();
  mockListSessions.mockReturnValueOnce(pending.promise);
  const ui = await render(<SecuritySettingsScreen />);

  expect(ui.getByTestId("settings-loading-skeleton")).toBeTruthy();

  await act(async () => {
    pending.resolve({
      sessions: [{
        id: "current",
        device_label: "This iPhone",
        platform: "ios",
        created_at: "2026-09-19T12:00:00Z",
        last_seen_at: "2026-09-19T12:00:00Z",
        current: true,
      }],
    });
  });
  expect(ui.queryByTestId("settings-loading-skeleton")).toBeNull();
  expect(ui.getByText("This iPhone")).toBeTruthy();
});

it("keeps security load errors distinct and retryable", async () => {
  mockListSessions
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce({ sessions: [] });
  const ui = await render(<SecuritySettingsScreen />);

  expect(ui.getByText("common.load_failed")).toBeTruthy();
  // With no devices shown, the failure is the page's, not the line over rows (review of #3197).
  expect(ui.queryByText("settings.list_refresh_failed")).toBeNull();
  expect(ui.queryByTestId("settings-loading-skeleton")).toBeNull();
  await fireEvent.press(ui.getByText("common.retry"));
  expect(mockListSessions).toHaveBeenCalledTimes(2);
});

// A failed read under rows already shown used to say nothing: the error lived in the empty
// list's slot (auth review, 2026-12-21). The rows stay, under a line saying they may be old.
it("says the list may be out of date when a later read fails, keeping the devices shown", async () => {
  const announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility").mockImplementation(() => {});
  jest.useFakeTimers();
  try {
    const { reportDisconnected, reportReconnected } = jest.requireActual<typeof import("@/lib/network/reconnectRefresh")>(
      "@/lib/network/reconnectRefresh",
    );
    mockListSessions
      .mockResolvedValueOnce({ sessions: [{ id: "tablet", device_label: "Tablet", platform: "android", created_at: null, last_seen_at: null, current: false }] })
      .mockRejectedValue(new Error("offline"));
    const ui = await render(<SecuritySettingsScreen />);
    await act(async () => {});
    expect(ui.queryByText("settings.list_refresh_failed")).toBeNull();
    await act(async () => {
      jest.advanceTimersByTime(1000);
      reportDisconnected();
      reportReconnected();
      await jest.advanceTimersByTimeAsync(10_000);
    });
    // The failed read and the page's own retry of it (`useFocusedList`).
    expect(mockListSessions.mock.calls.length).toBeGreaterThanOrEqual(2);
    expect(ui.getByText("Tablet")).toBeTruthy();
    expect(ui.getByText("settings.list_refresh_failed")).toBeTruthy();
    // Said as it appears, to VoiceOver and TalkBack alike (review of #3197).
    expect(ui.getByText("settings.list_refresh_failed").props.accessibilityLiveRegion).toBe("polite");
    expect(announce).toHaveBeenCalledWith("settings.list_refresh_failed");
  } finally {
    announce.mockRestore();
    jest.useRealTimers();
  }
});

it("haptics only after confirmed session revocation succeeds", async () => {
  const pending = deferred<void>();
  mockListSessions.mockResolvedValue({
    sessions: [{
      id: "other",
      device_label: "Other iPhone",
      platform: "ios",
      created_at: "2026-09-18T12:00:00Z",
      last_seen_at: "2026-09-18T12:00:00Z",
      current: false,
    }],
  });
  mockRevokeSession.mockReturnValue(pending.promise);
  const ui = await render(<SecuritySettingsScreen />);

  await fireEvent.press(ui.getByText("settings.revoke_session"));
  expect(mockDestructive).not.toHaveBeenCalled();
  const [title, message, buttons] = (Alert.alert as jest.Mock).mock.calls.at(-1);
  expect([title, message]).toEqual(["settings.revoke_session_confirm", "settings.revoke_session_body"]);
  expect(buttons.map((button: { text: string }) => button.text)).toEqual(["common.cancel", "settings.sign_out"]);
  const confirm = buttons.find(
    (button: { style?: string }) => button.style === "destructive",
  ).onPress;
  await act(() => { confirm(); });
  expect(mockDestructive).not.toHaveBeenCalled();

  await act(async () => { pending.resolve(); });
  expect(mockDestructive).toHaveBeenCalledTimes(1);
});

it("asks before signing out every other device, saying what that does", async () => {
  mockListSessions.mockResolvedValue({ sessions: [] });
  const ui = await render(<SecuritySettingsScreen />);

  await fireEvent.press(ui.getByText("settings.sign_out_all"));
  const [title, message, buttons] = (Alert.alert as jest.Mock).mock.calls.at(-1);
  expect([title, message]).toEqual(["settings.sign_out_all_confirm", "settings.sign_out_all_body"]);
  expect(buttons.map((button: { text: string }) => button.text)).toEqual(["common.cancel", "settings.sign_out"]);
});

it("says when a device was last active in the app's date format, or that it is unknown", async () => {
  mockListSessions.mockResolvedValue({
    sessions: [
      {
        id: "a",
        device_label: "Old iPad",
        platform: "ios",
        created_at: "2026-09-19T12:00:00Z",
        last_seen_at: null,
        current: false,
      },
      {
        id: "b",
        device_label: "Pixel",
        platform: "android",
        created_at: "2026-09-19T12:00:00Z",
        last_seen_at: "2026-09-19T12:00:00Z",
        current: true,
      },
    ],
  });
  const ui = await render(<SecuritySettingsScreen />);
  await act(async () => {});
  // A device with a name but no time is not an "Unknown device".
  expect(ui.getByText("Old iPad")).toBeTruthy();
  expect(ui.getByText(/settings\.last_active_unknown/)).toBeTruthy();
  expect(ui.queryByText("settings.unknown_device")).toBeNull();
  expect(ui.getAllByText(/^settings\.last_active(?!_unknown)/)).toHaveLength(1);
});
