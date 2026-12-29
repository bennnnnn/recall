import { Linking } from "react-native";
import i18n from "i18next";

import type { ActionFeedbackApi } from "@/contexts/actionFeedbackCore";
import { alertDialog } from "@/ui/overlay/dialogs";

/** What the app asks the phone for, each with its own words when it is off. */
type Permission = "microphone" | "location" | "notifications";

/** The phone's own page for the app, for a permission the phone will not ask about again. */
export async function openPhoneSettings(): Promise<void> {
  try {
    await Linking.openSettings();
  } catch (error) {
    console.warn("[settings] could not open Settings", error instanceof Error ? error.name : typeof error);
    void alertDialog({ title: i18n.t("common.open_settings_failed") });
  }
}

/**
 * A permission the user declined, said in red with a way to allow it (owner, 2026-12-29), wherever
 * it was needed. `askAgain` shows the phone's own prompt again, where the phone still allows that
 * (Android, after a first no). Without it (every iPhone after one no) only the phone's Settings can
 * turn it on, so that is what the button opens.
 */
export function showPermissionOff(
  feedback: ActionFeedbackApi | null | undefined,
  permission: Permission,
  askAgain: (() => void) | null,
): void {
  const message = i18n.t(`permissions.${permission}_off`);
  const action = askAgain
    ? { label: i18n.t("permissions.allow"), onPress: askAgain }
    : { label: i18n.t("common.open_settings"), onPress: () => void openPhoneSettings() };
  if (feedback) feedback.error(message, { action });
  else void alertDialog({ title: message, actions: [{ label: i18n.t("common.not_now"), style: "cancel" }, { ...action, style: "primary" }] });
}
