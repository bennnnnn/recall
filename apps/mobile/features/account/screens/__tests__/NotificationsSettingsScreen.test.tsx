import { Alert, AppState } from "react-native";
import { act, render } from "@testing-library/react-native";
import NotificationsSettingsScreen from "@/features/account/screens/NotificationsSettingsScreen";
import { cancelAllTodoReminders, syncTodoReminders } from "@/features/todos/model/todoReminders";
import { requestNotificationPermission, getNotificationPermissionGranted, registerRemotePushToken, unregisterRemotePushToken } from "@/features/notifications/model/pushNotifications";

type PushRegistration = Awaited<ReturnType<typeof registerRemotePushToken>>;

let mockSession = 0;
let mockFocused = true;
const mockUpdate = jest.fn();
const mockFeedback = { error: jest.fn() };
const mockSwitches: Record<string, { onValueChange: (value: boolean) => Promise<void>; disabled: boolean; value?: boolean }> = {};
const mockLinks: Record<string, { onPress: () => void; value: string }> = {};
let mockPicker: { onSelect: (key: string) => void };
let mockTimePicker: { visible: boolean; onConfirm: (time: { hour: number; minute: number }) => void };
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => mockSession }));
let mockUser: {
  id: string;
  reminder_lead_minutes: number;
  push_notifications_enabled: boolean;
  quiet_hours_enabled?: boolean;
  quiet_hours_start_minute?: number;
  quiet_hours_end_minute?: number;
  push_engagement_enabled?: boolean;
  push_answers_enabled?: boolean;
  push_suggestions_enabled?: boolean;
} = { id: "user", reminder_lead_minutes: 10, push_notifications_enabled: false };
jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ token: "token", user: mockUser, updateUser: mockUpdate }) }));
jest.mock("@/features/todos/context/TodosContext", () => ({ useTodos: () => ({ todos: [{ id: "stale-row" }] }) }));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => mockFeedback }));
jest.mock("@/lib/theme/colors", () => ({ useTheme: () => ({}) }));
jest.mock("@/features/account/components/settingsUi", () => ({
  // The real save: it calls the account's updateUser and reports a failure.
  useSettingSave: jest.requireActual("@/features/account/components/settingsUi").useSettingSave,
  SettingsPage: ({ children }: { children: React.ReactNode }) => children,
  SettingsGroup: ({ children }: { children: React.ReactNode }) => children,
  SettingsSwitchRow: (props: { title: string } & (typeof mockSwitches)[string]) => { mockSwitches[props.title] = props; return null; },
  SettingsLinkRow: (props: { title: string } & (typeof mockLinks)[string]) => { mockLinks[props.title] = props; return null; },
  SettingsMenuRow: (props: typeof mockPicker) => { mockPicker = props; return null; },
}));
jest.mock("@/ui/pickers/TimePickerDialog", () => ({
  TimePickerDialog: (props: typeof mockTimePicker) => {
    mockTimePicker = props;
    return null;
  },
}));
jest.mock("@/features/todos/model/todoReminders", () => ({ cancelAllTodoReminders: jest.fn(), syncTodoReminders: jest.fn() }));
jest.mock("@/features/notifications/model/pushNotifications", () => ({
  requestNotificationPermission: jest.fn(async () => "granted"),
  getNotificationPermissionGranted: jest.fn(async () => true),
  registerRemotePushToken: jest.fn(async () => undefined),
  unregisterRemotePushToken: jest.fn(async () => undefined),
}));
jest.mock("expo-router", () => ({ Redirect: () => null,
  useFocusEffect: (effect: () => void | (() => void)) => {
    const React = jest.requireActual("react");
    const focused = mockFocused;
    React.useEffect(() => focused ? effect() : undefined, [effect, focused]);
  },
}));
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}
beforeEach(() => {
  jest.clearAllMocks(); mockSession++; mockFocused = true; mockUpdate.mockResolvedValue(undefined);
  mockUser = { id: "user", reminder_lead_minutes: 10, push_notifications_enabled: false };
  jest.mocked(getNotificationPermissionGranted).mockResolvedValue(true);
  jest.spyOn(Alert, "alert").mockImplementation(() => {});
});

it("never resyncs a captured todo list after a delayed settings save", async () => {
  const saving = deferred<void>();
  mockUpdate.mockReturnValueOnce(saving.promise);
  await render(<NotificationsSettingsScreen />);
  await act(() => { mockPicker.onSelect("30"); });
  await act(async () => { saving.resolve(); });
  expect(mockUpdate).toHaveBeenCalledWith({ reminder_lead_minutes: 30 });
  expect(syncTodoReminders).not.toHaveBeenCalled();
  expect(cancelAllTodoReminders).not.toHaveBeenCalled();
});

it("offers no email reminders: push took their place", async () => {
  await render(<NotificationsSettingsScreen />);
  expect(Object.keys(mockSwitches).some((title) => title.includes("email"))).toBe(false);
});

it("saves one quiet-hours selection for the current account", async () => {
  mockUser = {
    id: "user",
    reminder_lead_minutes: 10,
    push_notifications_enabled: false,
    quiet_hours_enabled: true,
    quiet_hours_start_minute: 1320,
    quiet_hours_end_minute: 420,
  };
  await render(<NotificationsSettingsScreen />);
  await act(() => mockLinks["settings.quiet_hours_start"].onPress());
  expect(mockTimePicker.visible).toBe(true);

  await act(() => mockTimePicker.onConfirm({ hour: 23, minute: 15 }));

  expect(mockUpdate).toHaveBeenCalledTimes(1);
  expect(mockUpdate).toHaveBeenCalledWith({ quiet_hours_start_minute: 1395 });
});

it("rejects a quiet-hours save after the account changes", async () => {
  mockUser = {
    id: "user",
    reminder_lead_minutes: 10,
    push_notifications_enabled: false,
    quiet_hours_enabled: true,
    quiet_hours_start_minute: 1320,
    quiet_hours_end_minute: 420,
  };
  await render(<NotificationsSettingsScreen />);
  await act(() => mockLinks["settings.quiet_hours_start"].onPress());
  mockSession++;

  await act(() => mockTimePicker.onConfirm({ hour: 23, minute: 15 }));

  expect(mockUpdate).not.toHaveBeenCalled();
});

it("does not register push or change the next account after delayed permission", async () => {
  const permission = deferred<Awaited<ReturnType<typeof requestNotificationPermission>>>();
  jest.mocked(requestNotificationPermission).mockReturnValueOnce(permission.promise);
  await render(<NotificationsSettingsScreen />);
  let pending!: Promise<void>;
  await act(async () => { pending = mockSwitches["settings.push_notifications"].onValueChange(true); });
  // The switch is the user asking: a no earlier this launch does not stop its prompt.
  expect(requestNotificationPermission).toHaveBeenCalledWith({ userAsked: true });
  mockSession++;
  await act(async () => { permission.resolve("granted"); await pending; });
  expect(registerRemotePushToken).not.toHaveBeenCalled();
  expect(mockUpdate).not.toHaveBeenCalled();
});

it("rejects settings callbacks retained from a previous focus visit", async () => {
  const ui = await render(<NotificationsSettingsScreen />);
  const toggle = mockSwitches["settings.push_notifications"].onValueChange;
  mockFocused = false; await ui.rerender(<NotificationsSettingsScreen />);
  mockFocused = true; await ui.rerender(<NotificationsSettingsScreen />);
  await act(async () => { await toggle(false); });
  expect(mockUpdate).not.toHaveBeenCalled();
  expect(unregisterRemotePushToken).not.toHaveBeenCalled();
});

it("keeps a pending settings mutation locked when the screen remounts", async () => {
  const saving = deferred<void>();
  mockUpdate.mockReturnValueOnce(saving.promise);
  const first = await render(<NotificationsSettingsScreen />);
  let pending!: Promise<void>;
  await act(async () => { pending = mockSwitches["settings.push_notifications"].onValueChange(false); });
  await first.unmount();
  await render(<NotificationsSettingsScreen />);
  expect(mockSwitches["settings.push_notifications"].disabled).toBe(true);
  await act(async () => { await mockSwitches["settings.push_notifications"].onValueChange(true); });
  expect(mockUpdate).toHaveBeenCalledTimes(1);
  await act(async () => { saving.resolve(); await pending; });
  expect(mockSwitches["settings.push_notifications"].disabled).toBe(false);
});

it.each([false, true])("finishes disabling after unmount only in the same account (account changed: %s)", async (accountChanged) => {
  const saving = deferred<void>();
  mockUpdate.mockReturnValueOnce(saving.promise);
  const ui = await render(<NotificationsSettingsScreen />);
  let pending!: Promise<void>;
  await act(async () => { pending = mockSwitches["settings.push_notifications"].onValueChange(false); });
  await ui.unmount();
  if (accountChanged) mockSession++;
  await act(async () => { saving.resolve(); await pending; });
  expect(mockUpdate).toHaveBeenCalledWith({ push_notifications_enabled: false });
  expect(unregisterRemotePushToken).toHaveBeenCalledTimes(accountChanged ? 0 : 1);
});

it.each([false, true])("finishes enabling after registration while offscreen only in the same account (account changed: %s)", async (accountChanged) => {
  const registration = deferred<PushRegistration>();
  jest.mocked(registerRemotePushToken).mockReturnValueOnce(registration.promise);
  const ui = await render(<NotificationsSettingsScreen />);
  let pending!: Promise<void>;
  await act(async () => { pending = mockSwitches["settings.push_notifications"].onValueChange(true); });
  expect(registerRemotePushToken).toHaveBeenCalledTimes(1);
  await ui.unmount();
  if (accountChanged) mockSession++;
  await act(async () => { registration.resolve("registered"); await pending; });
  expect(mockUpdate).toHaveBeenCalledTimes(accountChanged ? 0 : 1);
  if (!accountChanged) expect(mockUpdate).toHaveBeenCalledWith({ push_notifications_enabled: true });
});

it.each([false, true])("shows a delayed permission denial only in its current view (unmounted: %s)", async (unmounted) => {
  const permission = deferred<Awaited<ReturnType<typeof requestNotificationPermission>>>();
  jest.mocked(requestNotificationPermission).mockReturnValueOnce(permission.promise);
  const ui = await render(<NotificationsSettingsScreen />);
  let pending!: Promise<void>;
  await act(async () => { pending = mockSwitches["settings.push_notifications"].onValueChange(true); });
  if (unmounted) await ui.unmount();
  await act(async () => { permission.resolve("blocked"); await pending; });
  expect(Alert.alert).toHaveBeenCalledTimes(unmounted ? 0 : 1);
  expect(registerRemotePushToken).not.toHaveBeenCalled();
  expect(mockUpdate).not.toHaveBeenCalled();
});

it("shows push off when OS permission is denied even if the server pref is on", async () => {
  mockUser = { id: "user", reminder_lead_minutes: 10, push_notifications_enabled: true };
  jest.mocked(getNotificationPermissionGranted).mockResolvedValue(false);
  await render(<NotificationsSettingsScreen />);
  await act(async () => { await Promise.resolve(); });
  expect(mockSwitches["settings.push_notifications"].value).toBe(false);
});

it("leaves the server pref on when enabling push is blocked by the OS", async () => {
  mockUser = { id: "user", reminder_lead_minutes: 10, push_notifications_enabled: true };
  jest.mocked(getNotificationPermissionGranted).mockResolvedValue(false);
  jest.mocked(requestNotificationPermission).mockResolvedValueOnce("blocked");
  await render(<NotificationsSettingsScreen />);
  await act(async () => { await Promise.resolve(); });
  await act(async () => { await mockSwitches["settings.push_notifications"].onValueChange(true); });
  expect(Alert.alert).toHaveBeenCalledWith(
    "permissions.notifications_title", "permissions.notifications_body",
    expect.arrayContaining([expect.objectContaining({ text: "common.open_settings" })]),
  );
  expect(registerRemotePushToken).not.toHaveBeenCalled();
  expect(mockUpdate).not.toHaveBeenCalled();
  expect(mockSwitches["settings.push_notifications"].value).toBe(false);
});

it("turns the switch off quietly when the user declines the system prompt", async () => {
  jest.mocked(getNotificationPermissionGranted).mockResolvedValue(false);
  jest.mocked(requestNotificationPermission).mockResolvedValueOnce("declined");
  await render(<NotificationsSettingsScreen />);
  await act(async () => { await Promise.resolve(); });
  await act(async () => { await mockSwitches["settings.push_notifications"].onValueChange(true); });
  expect(Alert.alert).not.toHaveBeenCalled();
  expect(registerRemotePushToken).not.toHaveBeenCalled();
  expect(mockUpdate).not.toHaveBeenCalled();
  expect(mockSwitches["settings.push_notifications"].value).toBe(false);
});

it("optimistically turns push on while registration is pending", async () => {
  const registration = deferred<PushRegistration>();
  jest.mocked(registerRemotePushToken).mockReturnValueOnce(registration.promise);
  await render(<NotificationsSettingsScreen />);

  let pending!: Promise<void>;
  await act(async () => {
    pending = mockSwitches["settings.push_notifications"].onValueChange(true);
    await Promise.resolve();
  });
  expect(mockSwitches["settings.push_notifications"].value).toBe(true);
  expect(mockSwitches["settings.push_notifications"].disabled).toBe(true);
  expect(mockUpdate).not.toHaveBeenCalled();

  await act(async () => {
    registration.resolve("registered");
    await pending;
  });
  expect(mockUpdate).toHaveBeenCalledWith({ push_notifications_enabled: true });
});

it("rolls an optimistic push enablement back when registration fails", async () => {
  jest.mocked(registerRemotePushToken).mockRejectedValueOnce(new Error("offline"));
  await render(<NotificationsSettingsScreen />);

  await act(async () => {
    await mockSwitches["settings.push_notifications"].onValueChange(true);
  });

  expect(mockSwitches["settings.push_notifications"].value).toBe(false);
  expect(mockUpdate).not.toHaveBeenCalled();
  expect(mockFeedback.error).toHaveBeenCalledWith("settings.push_register_failed");
});

it("rolls an optimistic push disablement back when the preference save fails", async () => {
  mockUser = { id: "user", reminder_lead_minutes: 10, push_notifications_enabled: true };
  mockUpdate.mockRejectedValueOnce(new Error("offline"));
  await render(<NotificationsSettingsScreen />);
  await act(async () => {
    await Promise.resolve();
  });

  await act(async () => {
    await mockSwitches["settings.push_notifications"].onValueChange(false);
  });

  expect(mockSwitches["settings.push_notifications"].value).toBe(true);
  expect(unregisterRemotePushToken).not.toHaveBeenCalled();
  expect(mockFeedback.error).toHaveBeenCalledWith("settings.push_register_failed");
});

it("surfaces an initial OS permission read failure and stays off", async () => {
  jest.mocked(getNotificationPermissionGranted).mockRejectedValueOnce(new Error("native failure"));
  await render(<NotificationsSettingsScreen />);
  await act(async () => {
    await Promise.resolve();
  });

  expect(mockSwitches["settings.push_notifications"].value).toBe(false);
  expect(mockFeedback.error).toHaveBeenCalledWith("settings.push_register_failed");
});

it("shows each push kind under the master switch and saves it alone", async () => {
  mockUser = { id: "user", reminder_lead_minutes: 10, push_notifications_enabled: true };
  await render(<NotificationsSettingsScreen />);
  await act(async () => {
    await Promise.resolve();
  });

  expect(mockSwitches["settings.push_reminders"].value).toBe(true);
  await act(async () => {
    await mockSwitches["settings.push_reminders"].onValueChange(false);
  });
  expect(mockUpdate).toHaveBeenCalledWith({ push_reminders_enabled: false });
});

it("saves answer alerts and suggestions independently on a supporting server", async () => {
  mockUser = {
    ...mockUser, push_notifications_enabled: true,
    push_answers_enabled: true, push_suggestions_enabled: false,
  };
  await render(<NotificationsSettingsScreen />);
  expect(mockSwitches["settings.push_answers"].value).toBe(true);
  expect(mockSwitches["settings.push_suggestions"].value).toBe(false);
  await act(async () => { await mockSwitches["settings.push_answers"].onValueChange(false); });
  await act(async () => { await mockSwitches["settings.push_suggestions"].onValueChange(true); });
  expect(mockUpdate.mock.calls).toEqual([
    [{ push_answers_enabled: false }], [{ push_suggestions_enabled: true }],
  ]);
});

it("keeps the combined switch on an older server", async () => {
  mockUser = { id: "user", reminder_lead_minutes: 10, push_notifications_enabled: true };
  await render(<NotificationsSettingsScreen />);
  await act(async () => {
    await Promise.resolve();
  });

  expect(mockSwitches["settings.push_engagement"].value).toBe(true);
  await act(async () => {
    await mockSwitches["settings.push_engagement"].onValueChange(false);
  });
  expect(mockUpdate.mock.calls).toEqual([[{ push_engagement_enabled: false }]]);
});

it("shows the suggestions and updates switch off when the account turned it off", async () => {
  mockUser = { id: "user", reminder_lead_minutes: 10, push_notifications_enabled: true, push_engagement_enabled: false };
  await render(<NotificationsSettingsScreen />);
  await act(async () => {
    await Promise.resolve();
  });
  expect(mockSwitches["settings.push_engagement"].value).toBe(false);
});

it("hides the push kinds while push is off", async () => {
  for (const key of Object.keys(mockSwitches)) delete mockSwitches[key];
  await render(<NotificationsSettingsScreen />);
  await act(async () => {
    await Promise.resolve();
  });
  expect(mockSwitches["settings.push_notifications"].value).toBe(false);
  expect(mockSwitches["settings.push_reminders"]).toBeUndefined();
  expect(mockSwitches["settings.push_engagement"]).toBeUndefined();
});

it("starts a new account with quiet hours, 10 pm to 7 am, on", async () => {
  // The owner's defaults (2026-11-11): an account the server has not said otherwise for.
  await render(<NotificationsSettingsScreen />);
  expect(mockSwitches["settings.quiet_hours"].value).toBe(true);
  expect(mockLinks["settings.quiet_hours_start"].value).toContain("10");
  expect(mockLinks["settings.quiet_hours_end"].value).toContain("7");
});

it("saves quick taps on two switches at once, without locking either", async () => {
  mockUser = { ...mockUser, push_notifications_enabled: true, quiet_hours_enabled: true };
  await render(<NotificationsSettingsScreen />);
  await act(async () => {
    await Promise.resolve();
  });
  mockUpdate.mockReturnValue(new Promise(() => {}));
  await act(async () => {
    void mockSwitches["settings.push_engagement"].onValueChange(false);
    void mockSwitches["settings.quiet_hours"].onValueChange(false);
  });
  expect(mockUpdate.mock.calls).toEqual([
    [{ push_engagement_enabled: false }],
    [{ quiet_hours_enabled: false }],
  ]);
  expect(mockSwitches["settings.push_engagement"].disabled).toBeFalsy();
});

describe("back from the phone's Settings", () => {
  const appState = new Set<(state: string) => void>();
  async function returnToApp() {
    await act(async () => { for (const listener of [...appState]) listener("background"); });
    await act(async () => { for (const listener of [...appState]) listener("active"); });
    await act(async () => { await Promise.resolve(); });
  }
  beforeEach(() => {
    appState.clear();
    jest.spyOn(AppState, "addEventListener").mockImplementation(((_type: string, listener: (state: string) => void) => {
      appState.add(listener);
      return { remove: () => appState.delete(listener) };
    }) as typeof AppState.addEventListener);
  });
  afterEach(() => jest.restoreAllMocks());

  it("shows a permission taken away while the page was open, and leaves the account's switch on", async () => {
    mockUser = { id: "user", reminder_lead_minutes: 10, push_notifications_enabled: true };
    jest.mocked(getNotificationPermissionGranted).mockResolvedValue(true);
    await render(<NotificationsSettingsScreen />);
    await act(async () => { await Promise.resolve(); });
    expect(mockSwitches["settings.push_notifications"].value).toBe(true);

    jest.mocked(getNotificationPermissionGranted).mockResolvedValue(false);
    await returnToApp();
    expect(mockSwitches["settings.push_notifications"].value).toBe(false);
    expect(mockUpdate).not.toHaveBeenCalled();
  });

  it("finishes turning on once the user allowed notifications in Settings after a refusal", async () => {
    mockUser = { id: "user", reminder_lead_minutes: 10, push_notifications_enabled: false };
    jest.mocked(getNotificationPermissionGranted).mockResolvedValue(false);
    jest.mocked(requestNotificationPermission).mockResolvedValueOnce("blocked");
    await render(<NotificationsSettingsScreen />);
    await act(async () => { await Promise.resolve(); });
    await act(async () => { await mockSwitches["settings.push_notifications"].onValueChange(true); });
    expect(registerRemotePushToken).not.toHaveBeenCalled();
    expect(mockUpdate).not.toHaveBeenCalled();

    jest.mocked(getNotificationPermissionGranted).mockResolvedValue(true);
    jest.mocked(registerRemotePushToken).mockResolvedValueOnce("registered");
    await returnToApp();
    await act(async () => { await Promise.resolve(); });
    expect(registerRemotePushToken).toHaveBeenCalledWith("token", true);
    expect(mockUpdate).toHaveBeenCalledWith({ push_notifications_enabled: true });
  });
});
