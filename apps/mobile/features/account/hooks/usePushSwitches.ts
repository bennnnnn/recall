import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

import { getSessionGeneration } from "@/lib/auth/session";
import { useOnForeground } from "@/lib/foregroundRefresh";
import {
  requestNotificationPermission,
  getNotificationPermissionGranted,
  registerRemotePushToken,
} from "@/features/notifications/model/pushNotifications";

type PushSwitchesOptions<K extends string> = {
  token: string | null;
  /** The account takes pushes (`push_notifications_enabled`, shown as no switch of its own);
   * null until the server has said. */
  serverEnabled: boolean | null;
  isCurrentView: () => boolean;
  /** Saves `kind` on, and every other kind as it was shown: off. */
  saveOnly: (kind: K) => Promise<void>;
  acquireMutation: () => (() => void) | null;
  /** The phone said no; `askAgain` turns the same switch on again, where the phone still shows its prompt. */
  onPermissionDenied: (askAgain: (() => void) | null) => void;
  onError: () => void;
};

/**
 * What every push switch needs from the phone. While pushes are `live` (the phone allows them and
 * the account takes them) each switch is only its own setting, saved by the page. While they are
 * not, every switch shows off, and `turnOn` turns on the one kind tapped, then asks for the
 * permission and registers the phone. A stale screen or a previous account never updates the current view.
 */
export function usePushSwitches<K extends string>({
  token,
  serverEnabled,
  isCurrentView,
  saveOnly,
  acquireMutation,
  onPermissionDenied,
  onError,
}: PushSwitchesOptions<K>) {
  const session = getSessionGeneration();
  const [turningOn, setTurningOn] = useState<K | null>(null);

  const sameAccount = useCallback(
    () => Boolean(token) && session === getSessionGeneration(),
    [session, token],
  );
  const isCurrent = useCallback(
    () => isCurrentView() && sameAccount(),
    [isCurrentView, sameAccount],
  );
  /** The phone's permission as the switches show it; null until first read. */
  const [permissionGranted, setPermissionGranted] = useState<boolean | null>(null);
  // Until the server and the phone have answered, the saved settings show: where
  // notifications are allowed, no switch flips as the page opens.
  const live = serverEnabled !== false && permissionGranted !== false;

  // The choice is saved before the phone is asked: whenever the permission comes (now, or later
  // in the phone's Settings), only the kind chosen is on, here and on the server. What it changes
  // belongs to the account, so it lands though the page was left meanwhile; its dialogs and
  // errors belong to the visit that asked.
  const turnOnRef = useRef<(kind: K) => Promise<void>>(async () => {});
  const turnOn = useCallback(async (kind: K) => {
    if (!token || !isCurrent()) return;
    const release = acquireMutation();
    if (!release) return;
    setTurningOn(kind);
    try {
      await saveOnly(kind);
      if (!sameAccount()) return;
      const answer = await requestNotificationPermission({ userAsked: true });
      if (!sameAccount()) return;
      setPermissionGranted(answer === "granted");
      if (answer !== "granted" && isCurrent()) {
        onPermissionDenied(answer === "declined" ? () => void turnOnRef.current(kind) : null);
      }
      // One that fails is tried again on each return to the app (attachPushForegroundSync).
      if (answer !== "granted") return;
      const registration = await registerRemotePushToken(token, true);
      if (registration === "no_permission" && sameAccount()) setPermissionGranted(false);
    } catch {
      if (isCurrent()) onError();
    } finally {
      setTurningOn(null);
      release();
    }
  }, [acquireMutation, isCurrent, onError, onPermissionDenied, sameAccount, saveOnly, token]);
  useLayoutEffect(() => { turnOnRef.current = turnOn; });

  // Read when the page opens and on each return to the app or the page: allowed or taken away
  // in the phone's Settings meanwhile, the switches show it. A permission taken away shows off
  // and leaves the account's settings alone.
  const readPermission = useCallback(() => {
    void getNotificationPermissionGranted()
      .then((granted) => {
        if (isCurrent()) setPermissionGranted(granted);
      })
      .catch(() => {
        if (!isCurrent()) return;
        setPermissionGranted(false);
        onError();
      });
  }, [isCurrent, onError]);
  useEffect(() => {
    if (isCurrent()) readPermission();
  }, [isCurrent, readPermission]);
  useOnForeground(() => {
    if (isCurrent()) readPermission();
  }, Boolean(token));

  return { live, checking: serverEnabled === null || permissionGranted === null, turningOn, turnOn };
}
