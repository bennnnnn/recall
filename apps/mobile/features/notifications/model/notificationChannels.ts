import * as Notifications from "expo-notifications";
import { AndroidImportance, AndroidNotificationVisibility } from "expo-notifications";

import { isExpoGo } from "@/lib/expoRuntime";

/** Installs that send this created the v2 channels, which carry the custom cue, and the
 * updates channel the engagement pushes use (the server's `UPDATES_ANDROID_CHANNELS`). */
export const UPDATES_ANDROID_CHANNELS = "updates";

/** Bundled in app.json. Android resource name is the basename. */
const BUNDLED_SOUND = "recall_notify.wav";

/**
 * The sound a reminder plays: the bundled cue in a build, the system sound in Expo Go, which
 * bundles none of the app's files and rejects a custom one ("Custom sound … not found").
 */
export function notificationSound(): string {
  return isExpoGo() ? "default" : BUNDLED_SOUND;
}

export const AndroidNotificationChannel = {
  reminders: "recall-reminders-v2",
  // An answer ready, a nudge back: its own channel, so the phone's settings can quiet it alone.
  updates: "recall-updates",
} as const;

/** One short pulse. The old pattern was three long buzzes. */
const REMINDER_VIBRATION_MS = [0, 80] as const;

export async function ensureAndroidNotificationChannels(names: {
  reminders: string;
  updates: string;
}): Promise<void> {
  // Android locks a channel's sound at creation, so this id is new.
  // Older reminder and inbox channels stay on the device.
  const sound = notificationSound();
  await Notifications.setNotificationChannelAsync(AndroidNotificationChannel.reminders, {
    name: names.reminders,
    importance: AndroidImportance.HIGH,
    vibrationPattern: [...REMINDER_VIBRATION_MS],
    enableVibrate: true,
    sound,
  });
  await Notifications.setNotificationChannelAsync(AndroidNotificationChannel.updates, {
    name: names.updates,
    importance: AndroidImportance.DEFAULT,
    // "Your answer is ready" shows the question the user typed: on a secure lock screen only
    // the app and the title show (owner, 2026-12-20). Android fixes this when the channel is
    // created, so an install that made it earlier keeps its old setting until reinstalled.
    // iOS hides every push's text while locked by default ("Show Previews: When Unlocked").
    lockscreenVisibility: AndroidNotificationVisibility.PRIVATE,
    vibrationPattern: [...REMINDER_VIBRATION_MS],
    enableVibrate: true,
    sound,
  });
}
