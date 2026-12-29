import { useEffect } from "react";
import { Platform } from "react-native";

import { reportFailure } from "@/lib/sentry";
import { createFilePref } from "@/lib/storage/filePrefs";
import { useFullScreenOpen } from "@/ui/overlay/fullScreenOpen";

/** Whether this install has had its one ask at sign-up, answered either way. */
const askedAtSignUp = createFilePref<boolean>(
  "recall.notifications-asked.txt",
  (raw) => raw === "1",
  (asked) => (asked ? "1" : "0"),
);

/** The first screen settles before the phone's prompt covers it. */
const ASK_AFTER_MS = 800;

/**
 * After the first sign-in on an install, the phone's own Allow notifications prompt, once, over
 * the first screen of the app (the owner, 2026-12-27), once no page of ours (the name, the tour)
 * covers it. No answer is followed by a dialog. Location, the microphone, the camera and photos are asked
 * for only when the user does something that needs them.
 */
export function useSignUpNotificationAsk(
  /** Signed in, and agreed to the AI disclosure: no screen of ours is still to come. */
  ready: boolean,
  pathname: string | null,
): void {
  // After the name page and the tour: one thing at a time.
  const covered = useFullScreenOpen();
  const due = Platform.OS !== "web" && !covered && ready && pathname === "/";
  useEffect(() => {
    if (!due) return;
    const timer = setTimeout(() => void ask().catch((error: unknown) => reportFailure("notification_ask", error)), ASK_AFTER_MS);
    return () => clearTimeout(timer);
  }, [due]);
}

async function ask(): Promise<void> {
  if (await askedAtSignUp.get()) return;
  const { requestNotificationPermission } = await import("@/features/notifications/model/pushNotifications");
  await requestNotificationPermission();
  // Kept once answered: an app closed under the prompt asks at the next open.
  await askedAtSignUp.set(true);
}

/** For tests: a fresh install. */
export const resetSignUpAskForTest = () => askedAtSignUp.set(false);
