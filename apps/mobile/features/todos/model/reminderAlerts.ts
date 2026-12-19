/**
 * Whether a saved reminder can alert, asked at the moment the user saves one.
 *
 * Local reminders run only with notification permission, and a background refresh never
 * asks for it (todoReminders.permitted); neither does the launch (pushNotifications.ts).
 * Saving a reminder with a time is an explicit action, so that is when the phone's own Allow
 * prompt shows (`requestNotificationPermission`), with nothing of Recall's before it. A no on
 * that prompt is an answer and is left alone: no save asks again until the next launch
 * (Android 13+ would show the prompt again, and a second no there is for good). A phone that
 * refused before shows no prompt: only then is the user told, once per app launch, with
 * Settings.
 */

/** `declined`: the user said no just now. `off`: refused before, so only Settings can turn it on. */
type ReminderAlerts = "on" | "declined" | "off";

let toldAlertsOff = false;
let declinedThisLaunch = false;

export async function allowReminderAlerts(): Promise<ReminderAlerts> {
  try {
    // Loaded on save, so every chat bubble that holds a card does not load expo-notifications.
    const push = await import("@/features/notifications/model/pushNotifications");
    // After a no this launch, a save only reads where things stand (turned on in Settings since).
    if (declinedThisLaunch) return (await push.getNotificationPermissionGranted()) ? "on" : "declined";
    const answer = await push.requestNotificationPermission();
    if (answer === "granted") return "on";
    declinedThisLaunch = answer === "declined";
    return declinedThisLaunch ? "declined" : "off";
  } catch {
    return "off";
  }
}

/** True the first time alerts are off since launch, so the user is told only once. */
export function shouldTellAlertsOff(): boolean {
  if (toldAlertsOff) return false;
  toldAlertsOff = true;
  return true;
}

/** For tests: tell and ask again. */
export function resetAlertsOffNoticeForTest(): void {
  toldAlertsOff = false;
  declinedThisLaunch = false;
}
