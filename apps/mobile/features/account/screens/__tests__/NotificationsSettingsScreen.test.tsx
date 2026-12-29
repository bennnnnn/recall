import { Alert, AppState } from "react-native";
import { act, render } from "@testing-library/react-native";
import NotificationsSettingsScreen from "@/features/account/screens/NotificationsSettingsScreen";
import { cancelAllTodoReminders, syncTodoReminders } from "@/features/todos/model/todoReminders";
import { requestNotificationPermission, getNotificationPermissionGranted, registerRemotePushToken, unregisterRemotePushToken } from "@/features/notifications/model/pushNotifications";

type PushRegistration = Awaited<ReturnType<typeof registerRemotePushToken>>;

let mockSession = 0;
let mockFocused = true;
let mockValidated = true;
const mockUpdate = jest.fn();
const mockFeedback = { error: jest.fn() };
const mockSwitches: Record<string, { onValueChange: (value: boolean) => Promise<void>; disabled: boolean; value?: boolean }> = {};
const mockLinks: Record<string, { onPress: () => void; value: string }> = {};
let mockPicker: { title: string; onSelect: (key: string) => void };
let mockTimePicker: { visible: boolean; onConfirm: (time: { hour: number; minute: number }) => void };
jest.mock("i18next", () => ({ __esModule: true, default: { t: (key: string) => key } }));
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => mockSession }));
let mockUser: {
  id: string;
  reminder_lead_minutes: number;
  push_notifications_enabled: boolean;
  quiet_hours_enabled?: boolean;
  quiet_hours_start_minute?: number;
  quiet_hours_end_minute?: number;
  push_reminders_enabled?: boolean;
  push_answers_enabled?: boolean;
  push_suggestions_enabled?: boolean;
} = { id: "user", reminder_lead_minutes: 10, push_notifications_enabled: false };
jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ token: "token", user: mockUser, updateUser: mockUpdate, profileValidated: mockValidated }) }));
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
const KINDS = ["settings.push_reminders", "settings.push_answers", "settings.push_suggestions"];
const shown = () => KINDS.map((title) => mockSwitches[title].value);
/** The first kind turned on: the account takes pushes again, of that kind only. */
const ONLY_REMINDERS = {
  push_notifications_enabled: true, push_reminders_enabled: true,
  push_answers_enabled: false, push_suggestions_enabled: false,
};
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}
beforeEach(() => {
  jest.clearAllMocks(); mockSession++; mockFocused = true; mockValidated = true; mockUpdate.mockResolvedValue(undefined);
  mockUser = { id: "user", reminder_lead_minutes: 10, push_notifications_enabled: false };
  jest.mocked(getNotificationPermissionGranted).mockResolvedValue(true);
  jest.spyOn(Alert, "alert").mockImplementation(() => {});
});

it("never resyncs a captured todo list after a delayed settings save", async () => {
  mockUser = { ...mockUser, push_notifications_enabled: true };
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

it("does not register push for the next account after delayed permission", async () => {
  const permission = deferred<Awaited<ReturnType<typeof requestNotificationPermission>>>();
  jest.mocked(requestNotificationPermission).mockReturnValueOnce(permission.promise);
  await render(<NotificationsSettingsScreen />);
  let pending!: Promise<void>;
  await act(async () => { pending = mockSwitches["settings.push_reminders"].onValueChange(true); });
  // The switch is the user asking: a no earlier this launch does not stop its prompt.
  expect(requestNotificationPermission).toHaveBeenCalledWith({ userAsked: true });
  mockSession++;
  await act(async () => { permission.resolve("granted"); await pending; });
  expect(registerRemotePushToken).not.toHaveBeenCalled();
});

it("rejects settings callbacks retained from a previous focus visit", async () => {
  const ui = await render(<NotificationsSettingsScreen />);
  const toggle = mockSwitches["settings.push_reminders"].onValueChange;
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
  await act(async () => { pending = mockSwitches["settings.push_reminders"].onValueChange(true); });
  await first.unmount();
  await render(<NotificationsSettingsScreen />);
  expect(mockSwitches["settings.push_reminders"].disabled).toBe(true);
  await act(async () => { await mockSwitches["settings.push_reminders"].onValueChange(true); });
  expect(mockUpdate).toHaveBeenCalledTimes(1);
  await act(async () => { saving.resolve(); await pending; });
  expect(mockSwitches["settings.push_reminders"].disabled).toBe(false);
});

it.each([false, true])("asks the phone after the choice is saved, offscreen only in the same account (account changed: %s)", async (accountChanged) => {
  const saving = deferred<void>();
  mockUpdate.mockReturnValueOnce(saving.promise);
  const ui = await render(<NotificationsSettingsScreen />);
  let pending!: Promise<void>;
  await act(async () => { pending = mockSwitches["settings.push_reminders"].onValueChange(true); });
  expect(mockUpdate).toHaveBeenCalledWith(ONLY_REMINDERS);
  expect(requestNotificationPermission).not.toHaveBeenCalled();
  await ui.unmount();
  if (accountChanged) mockSession++;
  await act(async () => { saving.resolve(); await pending; });
  expect(requestNotificationPermission).toHaveBeenCalledTimes(accountChanged ? 0 : 1);
  expect(registerRemotePushToken).toHaveBeenCalledTimes(accountChanged ? 0 : 1);
});

it.each([false, true])("shows a delayed permission denial only in its current view (unmounted: %s)", async (unmounted) => {
  const permission = deferred<Awaited<ReturnType<typeof requestNotificationPermission>>>();
  jest.mocked(requestNotificationPermission).mockReturnValueOnce(permission.promise);
  const ui = await render(<NotificationsSettingsScreen />);
  let pending!: Promise<void>;
  await act(async () => { pending = mockSwitches["settings.push_reminders"].onValueChange(true); });
  if (unmounted) await ui.unmount();
  await act(async () => { permission.resolve("blocked"); await pending; });
  expect(mockFeedback.error).toHaveBeenCalledTimes(unmounted ? 0 : 1);
  expect(registerRemotePushToken).not.toHaveBeenCalled();
  expect(mockUpdate.mock.calls).toEqual([[ONLY_REMINDERS]]);
});

it("shows push off when OS permission is denied even if the server pref is on", async () => {
  mockUser = { id: "user", reminder_lead_minutes: 10, push_notifications_enabled: true };
  jest.mocked(getNotificationPermissionGranted).mockResolvedValue(false);
  await render(<NotificationsSettingsScreen />);
  await act(async () => { await Promise.resolve(); });
  expect(mockSwitches["settings.push_reminders"].value).toBe(false);
});

it("saves the one kind chosen and offers Settings when the phone blocks notifications", async () => {
  mockUser = { ...mockUser, push_notifications_enabled: true };
  jest.mocked(getNotificationPermissionGranted).mockResolvedValue(false);
  jest.mocked(requestNotificationPermission).mockResolvedValueOnce("blocked");
  await render(<NotificationsSettingsScreen />);
  await act(async () => { await mockSwitches["settings.push_reminders"].onValueChange(true); });
  expect(mockFeedback.error).toHaveBeenCalledWith(
    "permissions.notifications_off", { action: { label: "common.open_settings", onPress: expect.any(Function) } },
  );
  expect(mockUpdate.mock.calls).toEqual([[ONLY_REMINDERS]]);
  expect(registerRemotePushToken).not.toHaveBeenCalled();
  expect(shown()).toEqual([false, false, false]);
});

it("turns the switch off and says notifications are off when the user declines the system prompt", async () => {
  jest.mocked(getNotificationPermissionGranted).mockResolvedValue(false);
  jest.mocked(requestNotificationPermission).mockResolvedValueOnce("declined");
  await render(<NotificationsSettingsScreen />);
  await act(async () => { await Promise.resolve(); });
  await act(async () => { await mockSwitches["settings.push_reminders"].onValueChange(true); });
  expect(mockFeedback.error).toHaveBeenCalledWith(
    "permissions.notifications_off", { action: { label: "permissions.allow", onPress: expect.any(Function) } },
  );
  expect(registerRemotePushToken).not.toHaveBeenCalled();
  expect(mockUpdate.mock.calls).toEqual([[ONLY_REMINDERS]]);
  expect(mockSwitches["settings.push_reminders"].value).toBe(false);
  // Allow asks the phone again, for the same switch.
  await act(async () => { mockFeedback.error.mock.calls[0][1].action.onPress(); });
  expect(requestNotificationPermission).toHaveBeenCalledTimes(2);
});

it("optimistically turns push on while registration is pending", async () => {
  const registration = deferred<PushRegistration>();
  jest.mocked(registerRemotePushToken).mockReturnValueOnce(registration.promise);
  await render(<NotificationsSettingsScreen />);

  let pending!: Promise<void>;
  await act(async () => {
    pending = mockSwitches["settings.push_reminders"].onValueChange(true);
    await Promise.resolve();
  });
  expect(mockSwitches["settings.push_reminders"].value).toBe(true);
  expect(mockSwitches["settings.push_reminders"].disabled).toBe(true);
  expect(mockUpdate.mock.calls).toEqual([[ONLY_REMINDERS]]);

  await act(async () => {
    registration.resolve("registered");
    await pending;
  });
  expect(mockUpdate).toHaveBeenCalledWith(ONLY_REMINDERS);
});

it("keeps the saved choice and says so when registration fails: the next return to the app retries it", async () => {
  mockUpdate.mockImplementation(async (patch) => { mockUser = { ...mockUser, ...patch }; });
  jest.mocked(registerRemotePushToken).mockRejectedValueOnce(new Error("offline"));
  await render(<NotificationsSettingsScreen />);
  await act(async () => { await mockSwitches["settings.push_reminders"].onValueChange(true); });
  expect(shown()).toEqual([true, false, false]);
  expect(mockFeedback.error).toHaveBeenCalledWith("settings.push_register_failed");
});

it("surfaces an initial OS permission read failure and stays off", async () => {
  jest.mocked(getNotificationPermissionGranted).mockRejectedValueOnce(new Error("native failure"));
  await render(<NotificationsSettingsScreen />);
  await act(async () => {
    await Promise.resolve();
  });

  expect(mockSwitches["settings.push_reminders"].value).toBe(false);
  expect(mockFeedback.error).toHaveBeenCalledWith("settings.push_register_failed");
});

it("saves answer alerts and suggestions independently", async () => {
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

it("starts a new account with answers and suggestions on", async () => {
  mockUser = { id: "user", reminder_lead_minutes: 10, push_notifications_enabled: true };
  await render(<NotificationsSettingsScreen />);
  expect(mockSwitches["settings.push_answers"].value).toBe(true);
  expect(mockSwitches["settings.push_suggestions"].value).toBe(true);
  // Review of #3156: nothing shipped with the combined switch, so no screen shows it.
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
    void mockSwitches["settings.push_suggestions"].onValueChange(false);
    void mockSwitches["settings.quiet_hours"].onValueChange(false);
  });
  expect(mockUpdate.mock.calls).toEqual([
    [{ push_suggestions_enabled: false }],
    [{ quiet_hours_enabled: false }],
  ]);
  expect(mockSwitches["settings.push_suggestions"].disabled).toBeFalsy();
});

it("has no switch over the others, and each one saves only itself", async () => {
  mockUser = { ...mockUser, push_notifications_enabled: true };
  for (const title of Object.keys(mockSwitches)) delete mockSwitches[title];
  await render(<NotificationsSettingsScreen />);
  expect(Object.keys(mockSwitches)).toEqual([...KINDS, "settings.quiet_hours"]);
  for (const title of KINDS) await act(async () => { await mockSwitches[title].onValueChange(false); });
  expect(mockUpdate.mock.calls).toEqual([
    [{ push_reminders_enabled: false }], [{ push_answers_enabled: false }], [{ push_suggestions_enabled: false }],
  ]);
});

it.each([true, false])("shows the reminder timing only under to-do reminders that are on (%s)", async (on) => {
  mockUser = { ...mockUser, push_notifications_enabled: true, push_reminders_enabled: on };
  mockPicker = undefined as never;
  await render(<NotificationsSettingsScreen />);
  expect(mockPicker?.title).toBe(on ? "settings.reminder_lead" : undefined);
  expect(shown()).toEqual([on, true, true]);
});

it("shows every kind off without the phone's permission, and turns on only the one tapped", async () => {
  mockUser = { ...mockUser, push_notifications_enabled: true };
  jest.mocked(getNotificationPermissionGranted).mockResolvedValue(false);
  const registration = deferred<PushRegistration>();
  jest.mocked(registerRemotePushToken).mockReturnValueOnce(registration.promise);
  await render(<NotificationsSettingsScreen />);
  expect(shown()).toEqual([false, false, false]);
  let pending!: Promise<void>;
  await act(async () => { pending = mockSwitches["settings.push_reminders"].onValueChange(true); });
  expect(shown()).toEqual([true, false, false]);
  await act(async () => { registration.resolve("registered"); await pending; });
  expect(mockUpdate).toHaveBeenCalledWith(ONLY_REMINDERS);
});

it("shows the switch off when registration finds the permission gone", async () => {
  mockUpdate.mockImplementation(async (patch) => { mockUser = { ...mockUser, ...patch }; });
  jest.mocked(registerRemotePushToken).mockResolvedValueOnce("no_permission");
  await render(<NotificationsSettingsScreen />);
  await act(async () => { await mockSwitches["settings.push_reminders"].onValueChange(true); });
  expect(shown()).toEqual([false, false, false]);
});

it("asks the phone for nothing when the choice did not save", async () => {
  mockUser = { ...mockUser, push_notifications_enabled: true };
  jest.mocked(getNotificationPermissionGranted).mockResolvedValue(false);
  mockUpdate.mockRejectedValueOnce(new Error("offline"));
  await render(<NotificationsSettingsScreen />);
  await act(async () => { await mockSwitches["settings.push_reminders"].onValueChange(true); });
  expect(requestNotificationPermission).not.toHaveBeenCalled();
  expect(registerRemotePushToken).not.toHaveBeenCalled();
  expect(shown()).toEqual([false, false, false]);
  expect(mockFeedback.error).toHaveBeenCalledWith("settings.push_register_failed");
});

it("shows the saved switches again after the page was left while one turned on", async () => {
  jest.mocked(getNotificationPermissionGranted).mockResolvedValue(false);
  const registration = deferred<PushRegistration>();
  jest.mocked(registerRemotePushToken).mockReturnValueOnce(registration.promise);
  const ui = await render(<NotificationsSettingsScreen />);
  let pending!: Promise<void>;
  await act(async () => { pending = mockSwitches["settings.push_reminders"].onValueChange(true); });
  jest.mocked(getNotificationPermissionGranted).mockResolvedValue(true);
  mockFocused = false; await ui.rerender(<NotificationsSettingsScreen />);
  mockFocused = true; await ui.rerender(<NotificationsSettingsScreen />);
  await act(async () => { registration.resolve("registered"); await pending; });
  mockUser = {
    ...mockUser, push_notifications_enabled: true,
    push_reminders_enabled: false, push_answers_enabled: true, push_suggestions_enabled: false,
  };
  await ui.rerender(<NotificationsSettingsScreen />);
  expect(shown()).toEqual([false, true, false]);
});

it("holds the switches as saved until the server's profile is in: its placeholder is not off", async () => {
  mockValidated = false;
  const ui = await render(<NotificationsSettingsScreen />);
  expect(shown()).toEqual([true, true, true]);
  for (const title of KINDS) expect(mockSwitches[title].disabled).toBe(true);
  mockValidated = true;
  mockUser = { ...mockUser, push_notifications_enabled: true };
  await ui.rerender(<NotificationsSettingsScreen />);
  for (const title of KINDS) expect(mockSwitches[title].disabled).toBe(false);
});

it("holds the switches until the phone says whether it allows notifications", async () => {
  mockUser = { ...mockUser, push_notifications_enabled: true };
  const allowed = deferred<boolean>();
  jest.mocked(getNotificationPermissionGranted).mockReturnValueOnce(allowed.promise);
  await render(<NotificationsSettingsScreen />);
  expect(mockSwitches["settings.push_answers"].disabled).toBe(true);
  await act(async () => { allowed.resolve(true); });
  expect(mockSwitches["settings.push_answers"].disabled).toBe(false);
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
    expect(mockSwitches["settings.push_reminders"].value).toBe(true);

    jest.mocked(getNotificationPermissionGranted).mockResolvedValue(false);
    await returnToApp();
    expect(mockSwitches["settings.push_reminders"].value).toBe(false);
    expect(mockUpdate).not.toHaveBeenCalled();
  });

  it("shows only the kind chosen once the user allows notifications in Settings after a refusal", async () => {
    mockUser = { ...mockUser, push_notifications_enabled: true };
    mockUpdate.mockImplementation(async (patch) => { mockUser = { ...mockUser, ...patch }; });
    jest.mocked(getNotificationPermissionGranted).mockResolvedValue(false);
    jest.mocked(requestNotificationPermission).mockResolvedValueOnce("blocked");
    const ui = await render(<NotificationsSettingsScreen />);
    await act(async () => { await mockSwitches["settings.push_reminders"].onValueChange(true); });
    // Leaving the page forgets nothing: the choice is the account's.
    await ui.unmount();
    await render(<NotificationsSettingsScreen />);
    expect(shown()).toEqual([false, false, false]);

    jest.mocked(getNotificationPermissionGranted).mockResolvedValue(true);
    await returnToApp();
    expect(shown()).toEqual([true, false, false]);
    expect(mockUpdate).toHaveBeenCalledTimes(1);
  });

});
