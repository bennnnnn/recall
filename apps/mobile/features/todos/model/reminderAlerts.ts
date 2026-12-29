/**
 * Whether a saved reminder can alert, asked at the moment the user saves one.
 *
 * Local reminders run only with notification permission, and a background refresh never
 * asks for it (todoReminders.permitted). It is asked once at sign-up (useSignUpNotificationAsk.ts).
 * Saving a reminder with a time is an explicit action, so where that ask is still open the
 * phone's own Allow prompt shows (`requestNotificationPermission`), nothing before it. After a no,
 * no ask the user did not make (a reminder's save, a trial reminder) shows the prompt again until
 * the next launch; the user is told once per launch, in red, that notifications are off, with a
 * way to allow them (`lib/permissionOff.ts`).
 */

/** `askable`: refused, and the phone would show its prompt again. `off`: only Settings can turn it on. */
type ReminderAlerts = "on" | "askable" | "off";

let toldAlertsOff = false;

export async function allowReminderAlerts(): Promise<ReminderAlerts> {
  try {
    // Loaded on save, so every chat bubble that holds a card does not load expo-notifications.
    const push = await import("@/features/notifications/model/pushNotifications");
    const answer = await push.requestNotificationPermission();
    if (answer === "granted") return "on";
    return answer === "declined" ? "askable" : "off";
  } catch {
    return "off";
  }
}

/** The phone's prompt again, asked for by the user (Allow on the red message). */
export async function askAlertsAgain(): Promise<void> {
  const push = await import("@/features/notifications/model/pushNotifications");
  await push.requestNotificationPermission({ userAsked: true });
}

/** True the first time alerts are off since launch, so the user is told only once. */
export function shouldTellAlertsOff(): boolean {
  if (toldAlertsOff) return false;
  toldAlertsOff = true;
  return true;
}

/** For tests: tell again. */
export function resetAlertsOffNoticeForTest(): void {
  toldAlertsOff = false;
}
