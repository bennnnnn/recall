import * as Notifications from "expo-notifications";

import {
  canRemindTrialEnd,
  cancelTrialReminder,
  followStoreTrial,
  keepTrialReminder,
  remindBeforeTrialEnds,
  trialAllowsReminder,
} from "@/features/billing/model/trialReminder";
import { ensureNotificationPermission, mayPromptUnasked } from "@/features/notifications/model/pushNotifications";
import { reportFailure } from "@/lib/sentry";

jest.mock("react-native", () => ({ Platform: { OS: "ios" } }));
jest.mock("expo-notifications", () => ({
  getPermissionsAsync: jest.fn(),
  getAllScheduledNotificationsAsync: jest.fn(async () => []),
  cancelScheduledNotificationAsync: jest.fn(async () => undefined),
  scheduleNotificationAsync: jest.fn(async () => "id"),
  SchedulableTriggerInputTypes: { DATE: "date" },
}));
jest.mock("@/features/notifications/model/pushNotifications", () => ({
  ensureNotificationPermission: jest.fn(async () => true),
  mayPromptUnasked: jest.fn(() => true),
}));
jest.mock("@/features/notifications/model/notificationChannels", () => ({
  AndroidNotificationChannel: { reminders: "recall-reminders-v2" },
  notificationSound: () => "default",
}));
jest.mock("@/lib/i18n", () => ({
  __esModule: true,
  default: { t: (key: string, options?: { price?: string }) => (options?.price ? `${key} ${options.price}` : key) },
}));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));
const mockRenewalPrice = jest.fn(async (_trial: unknown) => ({ priceString: "$59.99", period: "yearly" as const }));
jest.mock("@/features/billing/model/purchases", () => ({
  renewalPriceOf: (trial: unknown) => mockRenewalPrice(trial),
}));

const NOW = new Date(2026, 10, 23, 10, 0);
const ENDS = new Date(2026, 10, 26, 10, 0);

beforeEach(() => {
  jest.clearAllMocks();
  jest.mocked(ensureNotificationPermission).mockResolvedValue(true);
});

describe("remindBeforeTrialEnds", () => {
  it("sets one reminder for two days before the trial ends", async () => {
    await expect(remindBeforeTrialEnds(ENDS, "$59.99 / year", NOW)).resolves.toBe(true);
    const [request] = jest.mocked(Notifications.scheduleNotificationAsync).mock.calls[0];
    expect(request.identifier).toBe("recall-trial-ends");
    expect(request.trigger).toEqual({ type: "date", date: new Date(2026, 10, 24, 10, 0) });
    // A trial started again replaces the reminder, never adds a second.
    expect(Notifications.cancelScheduledNotificationAsync).toHaveBeenCalledWith("recall-trial-ends");
  });

  it("sets nothing when notifications are refused", async () => {
    jest.mocked(ensureNotificationPermission).mockResolvedValue(false);
    await expect(remindBeforeTrialEnds(ENDS, "$59.99 / year", NOW)).resolves.toBe(false);
    expect(Notifications.scheduleNotificationAsync).not.toHaveBeenCalled();
  });

  it("sets nothing for a trial two days or less from its end", async () => {
    await expect(remindBeforeTrialEnds(new Date(2026, 10, 25, 9, 0), "$7.99 / month", NOW)).resolves.toBe(false);
    expect(ensureNotificationPermission).not.toHaveBeenCalled();
  });

  it("never fails the purchase: a scheduling error is reported and answered false", async () => {
    const failure = new Error("scheduler down");
    jest.mocked(Notifications.scheduleNotificationAsync).mockRejectedValueOnce(failure);
    await expect(remindBeforeTrialEnds(ENDS, "$59.99 / year", NOW)).resolves.toBe(false);
    expect(reportFailure).toHaveBeenCalledWith("trial_reminder", failure);
  });
});

describe("canRemindTrialEnd", () => {
  it.each([
    [{ status: "granted", canAskAgain: false }, true],
    [{ status: "undetermined", canAskAgain: true }, true],
    [{ status: "denied", canAskAgain: false }, false],
  ])("answers %j with %s", async (permission, expected) => {
    jest.mocked(Notifications.getPermissionsAsync).mockResolvedValueOnce(permission as never);
    await expect(canRemindTrialEnd()).resolves.toBe(expected);
  });

  it("promises nothing after a no this launch, though Android could ask again", async () => {
    jest.mocked(mayPromptUnasked).mockReturnValueOnce(false);
    jest.mocked(Notifications.getPermissionsAsync).mockResolvedValueOnce({ status: "undetermined", canAskAgain: true } as never);
    await expect(canRemindTrialEnd()).resolves.toBe(false);
  });

  it("promises nothing when the phone cannot say", async () => {
    jest.mocked(Notifications.getPermissionsAsync).mockRejectedValueOnce(new Error("no module"));
    await expect(canRemindTrialEnd()).resolves.toBe(false);
    expect(reportFailure).toHaveBeenCalledWith("trial_reminder", expect.any(Error));
  });
});

describe("trialAllowsReminder", () => {
  it.each([
    [{ count: 3, unit: "day" as const }, true],
    [{ count: 2, unit: "day" as const }, false],
    [{ count: 1, unit: "week" as const }, true],
  ])("promises a reminder for %j: %s", (trial, expected) => {
    expect(trialAllowsReminder({ ...trial, priceString: "$0.00" })).toBe(expected);
  });
});

describe("keepTrialReminder", () => {
  const AT = new Date(2026, 10, 24, 10, 0).getTime();
  const price = jest.fn(async () => ({ priceString: "$7.99", period: "monthly" as const }));
  const scheduled = (at: number) =>
    jest.mocked(Notifications.getAllScheduledNotificationsAsync).mockResolvedValue([
      { identifier: "recall-trial-ends", content: { data: { type: "trial_ends", at } } },
    ] as never);

  beforeEach(() => {
    jest.mocked(Notifications.getAllScheduledNotificationsAsync).mockResolvedValue([]);
    jest.mocked(Notifications.getPermissionsAsync).mockResolvedValue({ status: "granted" } as never);
  });

  it("sets a lost reminder again at launch, from the store's date, without asking for notifications", async () => {
    await keepTrialReminder({ ends: ENDS, price }, NOW);
    const [request] = jest.mocked(Notifications.scheduleNotificationAsync).mock.calls[0];
    expect(request.trigger).toEqual({ type: "date", date: new Date(AT) });
    expect(request.content.body).toBe("notifications.trial_ends_body $7.99upgrade.per_month_suffix");
    expect(ensureNotificationPermission).not.toHaveBeenCalled();
  });

  it("leaves a reminder already set for the store's date alone", async () => {
    scheduled(AT);
    await keepTrialReminder({ ends: ENDS, price }, NOW);
    expect(Notifications.scheduleNotificationAsync).not.toHaveBeenCalled();
    expect(Notifications.cancelScheduledNotificationAsync).not.toHaveBeenCalled();
  });

  it("moves a reminder the store's date no longer matches", async () => {
    scheduled(AT - 3_600_000);
    await keepTrialReminder({ ends: ENDS, price }, NOW);
    expect(jest.mocked(Notifications.scheduleNotificationAsync).mock.calls[0][0].trigger).toEqual({ type: "date", date: new Date(AT) });
  });

  it("takes the reminder away when the trial is cancelled, converted or over", async () => {
    scheduled(AT);
    await keepTrialReminder(null, NOW);
    expect(Notifications.cancelScheduledNotificationAsync).toHaveBeenCalledWith("recall-trial-ends");
    expect(Notifications.scheduleNotificationAsync).not.toHaveBeenCalled();
  });

  it("sets nothing where notifications were never allowed: asking is the purchase's step", async () => {
    jest.mocked(Notifications.getPermissionsAsync).mockResolvedValue({ status: "undetermined", canAskAgain: true } as never);
    await keepTrialReminder({ ends: ENDS, price }, NOW);
    expect(Notifications.scheduleNotificationAsync).not.toHaveBeenCalled();
  });

  it("waits for a launch that can read the price when the store cannot say it", async () => {
    await keepTrialReminder({ ends: ENDS, price: async () => null }, NOW);
    expect(Notifications.scheduleNotificationAsync).not.toHaveBeenCalled();
  });

  it("never rejects: a failure is reported", async () => {
    const failure = new Error("scheduler down");
    jest.mocked(Notifications.getAllScheduledNotificationsAsync).mockRejectedValueOnce(failure);
    await expect(keepTrialReminder({ ends: ENDS, price }, NOW)).resolves.toBeUndefined();
    expect(reportFailure).toHaveBeenCalledWith("trial_reminder", failure);
  });
});

describe("cancelTrialReminder", () => {
  it("takes the reminder away (a sign-out)", async () => {
    await cancelTrialReminder();
    expect(Notifications.cancelScheduledNotificationAsync).toHaveBeenCalledWith("recall-trial-ends");
  });
});

describe("followStoreTrial", () => {
  beforeEach(() => {
    jest.mocked(Notifications.getAllScheduledNotificationsAsync).mockResolvedValue([]);
    jest.mocked(Notifications.getPermissionsAsync).mockResolvedValue({ status: "granted" } as never);
  });

  it("sets the reminder from the store's trial, at the price of the trial's own product", async () => {
    const trial = { ends: new Date(Date.now() + 3 * 24 * 3600_000), productId: "recall_pro", planId: "yearly" };
    await followStoreTrial(trial);
    expect(mockRenewalPrice).toHaveBeenCalledWith(trial);
    const [request] = jest.mocked(Notifications.scheduleNotificationAsync).mock.calls[0];
    expect(request.content.body).toBe("notifications.trial_ends_body $59.99upgrade.per_year_suffix");
  });

  it("asks the store for no price when there is no trial", async () => {
    await followStoreTrial(null);
    expect(mockRenewalPrice).not.toHaveBeenCalled();
    expect(Notifications.scheduleNotificationAsync).not.toHaveBeenCalled();
  });
});
