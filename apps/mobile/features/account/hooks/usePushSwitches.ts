import { useCallback, useEffect, useRef, useState } from "react";

import { getSessionGeneration } from "@/lib/auth/session";
import { useOnForeground } from "@/lib/foregroundRefresh";
import {
  requestNotificationPermission,
  getNotificationPermissionGranted,
  registerRemotePushToken,
} from "@/features/notifications/model/pushNotifications";

type PushSwitchesOptions<K extends string> = {
  token: string | null;
  /** The account takes pushes (`push_notifications_enabled`, shown as no switch of its own). */
  serverEnabled: boolean;
  isCurrentView: () => boolean;
  /** Saves `kind` on, and every other kind as it was shown: off. */
  saveOnly: (kind: K) => Promise<void>;
  acquireMutation: () => (() => void) | null;
  onPermissionDenied: () => void;
  onError: () => void;
};

/**
 * The phone's permission, read when the page opens and again by `read` (each return to the
 * app): allowed or taken away in the phone's Settings meanwhile, the switches show it.
 */
function usePushPermission(isCurrent: () => boolean, onError: () => void) {
  const [permissionGranted, setPermissionGranted] = useState<boolean | null>(null);
  const read = useCallback((active: () => boolean = () => true, then?: (granted: boolean) => void) => {
    void getNotificationPermissionGranted()
      .then((granted) => {
        if (!active() || !isCurrent()) return;
        setPermissionGranted(granted);
        then?.(granted);
      })
      .catch(() => {
        if (!active() || !isCurrent()) return;
        setPermissionGranted(false);
        onError();
      });
  }, [isCurrent, onError]);

  useEffect(() => {
    if (!isCurrent()) return;
    let active = true;
    read(() => active);
    return () => {
      active = false;
    };
  }, [isCurrent, read]);
  return { permissionGranted, setPermissionGranted, read };
}

/**
 * What every push switch needs from the phone. While pushes are `live` (the phone allows them and
 * the account takes them) each switch is only its own setting, saved by the page. While they are
 * not, every switch shows off, and `turnOn` asks for the permission, registers the phone and turns
 * on the one kind tapped. A stale screen or a previous account never updates the current view.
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
  const { permissionGranted, setPermissionGranted, read: readPermission } = usePushPermission(isCurrent, onError);

  // Until the phone has answered, the saved settings show: no switch flips as the page opens.
  const live = serverEnabled && permissionGranted !== false;

  /** The kind turned on that the phone refused: allowed later, it finishes turning on. */
  const wanted = useRef<K | null>(null);

  // The switches show off, and the account's settings stay as they were: allowing notifications
  // later in the phone's Settings brings them back on the next return to the app.
  const setDenied = useCallback((kind: K, offerSettings: boolean) => {
    if (!isCurrent()) return;
    wanted.current = offerSettings ? kind : null;
    setPermissionGranted(false);
    if (offerSettings) onPermissionDenied();
  }, [isCurrent, onPermissionDenied, setPermissionGranted]);

  const turnOn = useCallback(async (kind: K) => {
    if (!token || !isCurrent()) return;
    const release = acquireMutation();
    if (!release) return;
    setTurningOn(kind);

    wanted.current = null;
    try {
      const answer = await requestNotificationPermission({ userAsked: true });
      if (!sameAccount()) return;
      if (answer !== "granted") {
        setDenied(kind, answer === "blocked");
        return;
      }

      const registration = await registerRemotePushToken(token, true);
      if (!sameAccount()) return;
      if (registration === "no_permission") {
        setDenied(kind, true);
        return;
      }
      await saveOnly(kind);
      // Only once saved: a permission granted over a failed save would show every kind on.
      if (isCurrent()) setPermissionGranted(true);
    } catch {
      if (isCurrent()) onError();
    } finally {
      if (isCurrent()) setTurningOn(null);
      release();
    }
  }, [
    acquireMutation,
    isCurrent,
    onError,
    sameAccount,
    saveOnly,
    setDenied,
    setPermissionGranted,
    token,
  ]);

  // Back from the phone's Settings: the switches show the permission as it now is. One the
  // user turned on and the phone refused finishes turning on once it is allowed (no ask: it
  // is granted, so the token registers and the setting saves). A permission taken away shows
  // off and leaves the account's settings alone.
  useOnForeground(() => {
    if (!isCurrent()) return;
    readPermission(undefined, (granted) => {
      if (granted && wanted.current !== null) void turnOn(wanted.current);
    });
  }, Boolean(token));

  return { live, checking: permissionGranted === null, turningOn, turnOn };
}
