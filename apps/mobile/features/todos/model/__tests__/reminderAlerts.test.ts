import {
  allowReminderAlerts,
  resetAlertsOffNoticeForTest,
  shouldTellAlertsOff,
} from "@/features/todos/model/reminderAlerts";
import {
  getNotificationPermissionGranted,
  requestNotificationPermission,
} from "@/features/notifications/model/pushNotifications";

jest.mock("@/features/notifications/model/pushNotifications", () => ({
  getNotificationPermissionGranted: jest.fn(),
  requestNotificationPermission: jest.fn(),
}));

beforeEach(() => {
  jest.clearAllMocks();
  resetAlertsOffNoticeForTest();
});

it.each([
  ["granted", "on"],
  // A no on the phone's prompt just now: the user's answer, which no Settings dialog follows.
  ["declined", "declined"],
  // Refused before: the phone asks no more, and only Settings can turn alerts on.
  ["blocked", "off"],
] as const)("the phone's answer %s means alerts are %s", async (answer, alerts) => {
  jest.mocked(requestNotificationPermission).mockResolvedValue(answer);
  await expect(allowReminderAlerts()).resolves.toBe(alerts);
});

it("after a no, no save asks again this launch: it reads whether Settings turned alerts on", async () => {
  jest.mocked(requestNotificationPermission).mockResolvedValue("declined");
  await expect(allowReminderAlerts()).resolves.toBe("declined");
  jest.mocked(getNotificationPermissionGranted).mockResolvedValue(false);
  await expect(allowReminderAlerts()).resolves.toBe("declined");
  jest.mocked(getNotificationPermissionGranted).mockResolvedValue(true);
  await expect(allowReminderAlerts()).resolves.toBe("on");
  expect(requestNotificationPermission).toHaveBeenCalledTimes(1);
});

it("a failed ask counts as off, never as an error", async () => {
  jest.mocked(requestNotificationPermission).mockRejectedValue(new Error("native"));
  await expect(allowReminderAlerts()).resolves.toBe("off");
});

it("tells the user once per launch", () => {
  expect(shouldTellAlertsOff()).toBe(true);
  expect(shouldTellAlertsOff()).toBe(false);
  resetAlertsOffNoticeForTest();
  expect(shouldTellAlertsOff()).toBe(true);
});
