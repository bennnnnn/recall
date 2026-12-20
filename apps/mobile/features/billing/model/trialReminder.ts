/**
 * The plans page promises a reminder two days before a free trial ends: this keeps it. It
 * is a notification on this phone for that moment, saying what the plan then costs unless
 * cancelled: a user who cancelled in the store and never opened Raylem again still has it
 * (short, owner 2026-12-19: no line on where to cancel). One trial at a time, so a new one
 * replaces it.
 *
 * The moment is the store's: when RevenueCat says the trial expires (`StoreTrial`), never
 * this phone's clock plus the trial's length, which a changed clock or a store that counts
 * otherwise would put on the wrong day. Two days ahead, so the user still has a whole day
 * before the store's 24-hour cancellation cutoff (Terms: cancel at least 24 hours before).
 *
 * It follows the store (`followStoreTrial`, run on every customer-info update, so also at
 * each launch): a trial cancelled, converted to a paid period or expired takes it away, and
 * a phone that lost it (a reinstall) sets it again. A sign-out takes it away too
 * (`lib/auth/signOutCleanup.ts`).
 */
import * as Notifications from "expo-notifications";
import { Platform } from "react-native";

import { AndroidNotificationChannel, notificationSound } from "@/features/notifications/model/notificationChannels";
import { ensureNotificationPermission, mayPromptUnasked } from "@/features/notifications/model/pushNotifications";
import { priceWithPeriod } from "@/features/billing/model/planCopy";
import { type FreeTrial, type RenewalPrice, renewalPriceOf, type StoreTrialEnd } from "@/features/billing/model/purchases";
import i18n from "@/lib/i18n";
import type { Translate } from "@/lib/i18n/translate";
import { reportFailure } from "@/lib/sentry";

const TRIAL_REMINDER_ID = "recall-trial-ends";
const DAY_MS = 24 * 60 * 60_000;
/** How long before the trial ends the reminder comes (the notification's title says 2 days). */
const REMIND_BEFORE_MS = 2 * DAY_MS;
/** " / month", " / year": `priceWithPeriod` asks only for its suffix key. */
const periodSuffix = ((key: string) => i18n.t(key)) as Translate;
const TRIAL_UNIT_DAYS: Record<FreeTrial["unit"], number> = { day: 1, week: 7, month: 28, year: 365 };

/** A free trial as the store holds it: when it ends, and the price it then renews at. */
type StoreTrial = {
  ends: Date;
  /** The store's price and period; null when it could not say (the reminder then waits for a launch that can). */
  price: () => Promise<RenewalPrice | null>;
};

/** A trial long enough for the reminder to come before it ends (a 3-day trial is; 2 days is not). */
export function trialAllowsReminder(trial: FreeTrial): boolean {
  return trial.count * TRIAL_UNIT_DAYS[trial.unit] * DAY_MS > REMIND_BEFORE_MS;
}

/**
 * Whether the page may promise the reminder: notifications are on, or the phone can still
 * ask and the user has not said no this launch. Turned off in Settings, nothing could arrive, so the page says nothing.
 */
export async function canRemindTrialEnd(): Promise<boolean> {
  try {
    const permission = await Notifications.getPermissionsAsync();
    // A no this launch ends the asking (`mayPromptUnasked`), though Android could ask again.
    return permission.status === "granted" || (permission.canAskAgain && mayPromptUnasked());
  } catch (error) {
    reportFailure("trial_reminder", error);
    return false;
  }
}

function reminderAt(trialEnds: Date): Date {
  return new Date(trialEnds.getTime() - REMIND_BEFORE_MS);
}

async function schedule(at: Date, price: string): Promise<void> {
  await Notifications.cancelScheduledNotificationAsync(TRIAL_REMINDER_ID);
  await Notifications.scheduleNotificationAsync({
    identifier: TRIAL_REMINDER_ID,
    content: {
      title: i18n.t("notifications.trial_ends_title"),
      body: i18n.t("notifications.trial_ends_body", { price }),
      // `at` tells a later launch this reminder is already the one the store's date asks for.
      data: { type: "trial_ends", at: at.getTime() },
      sound: notificationSound(),
      ...(Platform.OS === "android" ? { channelId: AndroidNotificationChannel.reminders } : {}),
    },
    trigger: { type: Notifications.SchedulableTriggerInputTypes.DATE, date: at },
  });
}

/**
 * Sets the reminder for two days before `trialEnds` (the store's date), asking for
 * notifications first if the phone has not been asked (the purchase is the user's own
 * step). Resolves whether it is set; never rejects, so a purchase never fails on it.
 */
export async function remindBeforeTrialEnds(trialEnds: Date, price: string, now: Date = new Date()): Promise<boolean> {
  const at = reminderAt(trialEnds);
  if (at.getTime() <= now.getTime()) return false;
  try {
    if (!(await ensureNotificationPermission())) return false;
    await schedule(at, price);
    return true;
  } catch (error) {
    reportFailure("trial_reminder", error);
    return false;
  }
}

/** The reminder's moment, as this phone has it scheduled; null for none. */
async function scheduledAt(): Promise<number | null> {
  const scheduled = await Notifications.getAllScheduledNotificationsAsync();
  const reminder = scheduled.find((request) => request.identifier === TRIAL_REMINDER_ID);
  const at = reminder?.content.data?.at;
  return typeof at === "number" ? at : reminder ? Number.NaN : null;
}

/** Takes the reminder away: the trial is over, cancelled or converted, or the account left. */
export async function cancelTrialReminder(): Promise<void> {
  try {
    await Notifications.cancelScheduledNotificationAsync(TRIAL_REMINDER_ID);
  } catch (error) {
    reportFailure("trial_reminder", error);
  }
}

/**
 * Holds the reminder to the store's trial: none without a trial that will renew, else one
 * for two days before its end. Never asks for notifications (that is the purchase's step):
 * without them nothing is set. A reminder already set for that moment is left alone.
 * Never rejects.
 */
export async function keepTrialReminder(trial: StoreTrial | null, now: Date = new Date()): Promise<void> {
  try {
    const at = trial ? reminderAt(trial.ends) : null;
    if (!trial || !at || at.getTime() <= now.getTime()) {
      if ((await scheduledAt()) !== null) await cancelTrialReminder();
      return;
    }
    if ((await scheduledAt()) === at.getTime()) return;
    if ((await Notifications.getPermissionsAsync()).status !== "granted") return;
    const price = await trial.price();
    if (price) await schedule(at, priceWithPeriod(price, periodSuffix));
  } catch (error) {
    reportFailure("trial_reminder", error);
  }
}

/** The store's trial on each customer-info update (`registerPlanChangeListener`): the reminder
 * follows it, its price read from the trial's own product only when one is to be set. */
export function followStoreTrial(trial: StoreTrialEnd | null): Promise<void> {
  return keepTrialReminder(trial && { ends: trial.ends, price: () => renewalPriceOf(trial) });
}
