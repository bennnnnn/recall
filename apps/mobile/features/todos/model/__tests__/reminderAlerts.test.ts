import {
  allowReminderAlerts,
  askAlertsAgain,
  resetAlertsOffNoticeForTest,
  shouldTellAlertsOff,
} from "@/features/todos/model/reminderAlerts";
import { requestNotificationPermission } from "@/features/notifications/model/pushNotifications";

import { onAppEvent } from "@/lib/appEvents";

jest.mock("@/features/notifications/model/pushNotifications", () => ({
  requestNotificationPermission: jest.fn(),
}));

beforeEach(() => {
  jest.clearAllMocks();
  resetAlertsOffNoticeForTest();
});

it.each([
  ["granted", "on"],
  // Refused, and the phone would show its prompt again.
  ["declined", "askable"],
  // Refused: the phone asks no more, and only Settings can turn alerts on.
  ["blocked", "off"],
] as const)("the phone's answer %s means alerts are %s", async (answer, alerts) => {
  jest.mocked(requestNotificationPermission).mockResolvedValue(answer);
  await expect(allowReminderAlerts()).resolves.toBe(alerts);
});


it("asks the phone again when the user taps Allow", async () => {
  const allowed = jest.fn();
  const stop = onAppEvent("alertsAllowed", allowed);
  jest.mocked(requestNotificationPermission).mockResolvedValueOnce("declined");
  await askAlertsAgain();
  expect(requestNotificationPermission).toHaveBeenCalledWith({ userAsked: true });
  expect(allowed).not.toHaveBeenCalled();
  jest.mocked(requestNotificationPermission).mockResolvedValueOnce("granted");
  await askAlertsAgain();
  expect(allowed).toHaveBeenCalledTimes(1);
  stop();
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
