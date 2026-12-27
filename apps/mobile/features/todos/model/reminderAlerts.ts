/**
 * Whether a saved reminder can alert, asked at the moment the user saves one.
 *
 * Local reminders run only with notification permission, and a background refresh never
 * asks for it (todoReminders.permitted). It is asked once at sign-up (useSignUpNotificationAsk.ts).
 * Saving a reminder with a time is an explicit action, so where that ask is still open the
 * phone's own Allow prompt shows (`requestNotificationPermission`), nothing before it. A no on
 * that prompt is an answer and is left alone: no ask the user did not make (a reminder's save,
 * a trial reminder) shows the prompt again until the next launch (`requestNotificationPermission`
 * keeps it); a switch the user turns on in Settings → Notifications still may. A phone that refused
 * before shows no prompt: only then is the user told, once per app launch, with Settings.
 */

/** `declined`: the user said no just now. `off`: refused before, so only Settings can turn it on. */
type ReminderAlerts = "on" | "declined" | "off";

let toldAlertsOff = false;

export async function allowReminderAlerts(): Promise<ReminderAlerts> {
  try {
    // Loaded on save, so every chat bubble that holds a card does not load expo-notifications.
    const push = await import("@/features/notifications/model/pushNotifications");
    const answer = await push.requestNotificationPermission();
    if (answer === "granted") return "on";
    return answer === "declined" ? "declined" : "off";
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

/** For tests: tell again. */
export function resetAlertsOffNoticeForTest(): void {
  toldAlertsOff = false;
}
