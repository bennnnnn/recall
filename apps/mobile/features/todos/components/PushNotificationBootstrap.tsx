import { useEffect, useRef, useState } from "react";
import * as Notifications from "expo-notifications";
import { usePathname, useRootNavigationState, useRouter } from "expo-router";

import { useNavigationActions } from "@/contexts/NavigationActions";
import { needsAiDataConsent, SIGN_IN_ROUTES } from "@/features/auth/model/aiConsent";
import { useAuthOptional } from "@/contexts/AuthContext";
import { useNetwork } from "@/contexts/NetworkContext";
import {
  configurePushNotificationHandler,
  handlePushNotificationResponse,
} from "@/features/notifications/model/pushNotifications";
import {
  cancelTodoReminder,
} from "@/features/todos/model/todoReminders";
import {
  isRemotePushTrigger,
  todoIdFromNotificationData,
} from "@/features/todos/model/todoReminderPush";
import { useLatestRef } from "@/lib/latestRef";

type Response = Notifications.NotificationResponse;
type Tap = { response: Response; account?: string };

// Recurring local reminders reuse the same request identifier for later deliveries.
function delivery(response: Response) {
  const { date, request } = response.notification;
  return JSON.stringify([request.identifier, date]);
}

function consume(response: Response) {
  try {
    const latest = Notifications.getLastNotificationResponse();
    if (latest && delivery(latest) === delivery(response)) {
      Notifications.clearLastNotificationResponse();
    }
  } catch {
    console.warn("[notifications] Could not clear startup notification");
  }
}

/** Register before reading the SDK's synchronous launch response. Both sources
 * enter one queue, where a more recent tap supersedes a pending destination. */
function useNotificationTap(account: string | undefined, arrived: () => void) {
  const owner = useLatestRef(account);
  const arrivedRef = useLatestRef(arrived);
  const [tap, setTap] = useState<Tap | null>(null);
  const seen = useRef(new Set<string>());
  useEffect(() => {
    configurePushNotificationHandler();
    let active = true;
    const accept = (response: Response) => {
      if (!active) return;
      const id = delivery(response);
      if (seen.current.has(id)) return;
      seen.current.add(id);
      if (seen.current.size > 32) seen.current.delete(Array.from(seen.current)[0]);
      setTap({ response, account: owner.current });
      // The tap moved the app as it came, not once it is acted on (review of #3163).
      arrivedRef.current();
    };
    const responseSub = Notifications.addNotificationResponseReceivedListener(accept);
    try {
      const startup = Notifications.getLastNotificationResponse();
      // The listener's echo of this tap, if any, is the same delivery and is dropped by `seen`.
      if (startup) accept(startup);
    } catch {
      console.warn("[notifications] Could not restore startup notification");
    }
    const receivedSub = Notifications.addNotificationReceivedListener((notification) => {
      if (!active) return;
      if (!isRemotePushTrigger(notification.request.trigger)) return;
      const todoId = todoIdFromNotificationData(
        notification.request.content.data as Record<string, unknown>,
      );
      if (todoId) void cancelTodoReminder(todoId).catch(() => {
        if (active) console.warn("[notifications] Could not cancel duplicate reminder");
      });
    });
    return () => {
      active = false;
      responseSub.remove();
      receivedSub.remove();
    };
  }, [owner, arrivedRef]);
  return { tap, setTap };
}

/** Protected routes are available only after sign-in and any required consent. */
export function PushNotificationBootstrap() {
  const router = useRouter();
  const pathname = usePathname();
  const ready = Boolean(useRootNavigationState()?.key);
  const auth = useAuthOptional();
  const navigation = useNavigationActions();
  const account = auth?.user?.id;
  const { tap, setTap } = useNotificationTap(account, navigation.external);
  // A cached account shows before /auth/me confirms it: a tap waits for that answer, or acts on
  // the cached session when offline, as an opened file does (review of #3163).
  const { isOffline } = useNetwork();
  const signInConfirmed = Boolean(auth?.profileValidated) || isOffline;

  useEffect(() => {
    if (!tap) return;
    if (tap.account && tap.account !== account) {
      consume(tap.response);
      setTap((pending) => pending === tap ? null : pending);
      return;
    }
    if (!ready || !signInConfirmed || !auth?.token || !account || needsAiDataConsent(auth.user) ||
      SIGN_IN_ROUTES.has(pathname)) {
      // Bind a signed-out tap to the first account, even while waiting for consent.
      if (account && !tap.account) setTap((pending) => pending === tap ? { ...tap, account } : pending);
      return;
    }
    setTap((pending) => pending === tap ? null : pending);
    navigation.external();
    const data = tap.response.notification.request.content.data;
    void handlePushNotificationResponse(router, data, pathname).then(
      () => consume(tap.response),
      () => console.warn("[notifications] Could not open notification"),
    );
  }, [account, auth, navigation, pathname, ready, router, setTap, signInConfirmed, tap]);

  return null;
}
