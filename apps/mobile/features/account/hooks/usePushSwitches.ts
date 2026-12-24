import { useCallback, useEffect, useRef, useState } from "react";

import { getSessionGeneration } from "@/lib/auth/session";
import { useOnForeground } from "@/lib/foregroundRefresh";
import { useLatestRef } from "@/lib/latestRef";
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
  /** The phone's permission as the switches show it; null until first read. */
  const [permissionGranted, setPermissionGranted] = useState<boolean | null>(null);
  /**
   * The kind being turned on, until it is saved or the user declines. Meanwhile a permission
   * granted is never shown by itself: that would show every kind on by its old setting.
   */
  const wanted = useRef<K | null>(null);

  // Until the phone has answered, the saved settings show: no switch flips as the page opens.
  const live = serverEnabled && permissionGranted !== false;

  // What it changes belongs to the account, so it lands though the page was left meanwhile;
  // its dialogs and errors belong to the visit that asked.
  const turnOn = useCallback(async (kind: K) => {
    if (!token || !isCurrent()) return;
    const release = acquireMutation();
    if (!release) return;
    wanted.current = kind;
    setTurningOn(kind);
    try {
      const answer = await requestNotificationPermission({ userAsked: true });
      if (!sameAccount()) return;
      const registration = answer === "granted" ? await registerRemotePushToken(token, true) : "no_permission";
      if (!sameAccount()) return;
      if (registration === "no_permission") {
        // The account's settings stay as they were.
        setPermissionGranted(false);
        if (answer === "declined") wanted.current = null;
        else if (isCurrent()) onPermissionDenied();
        return;
      }
      await saveOnly(kind);
      wanted.current = null;
      setPermissionGranted(true);
    } catch {
      if (isCurrent()) onError();
    } finally {
      setTurningOn(null);
      release();
    }
  }, [acquireMutation, isCurrent, onError, onPermissionDenied, sameAccount, saveOnly, token]);

  // Read when the page opens and on each return to the app or the page: allowed or taken away
  // in the phone's Settings meanwhile, the switches show it, and a wanted kind finishes turning
  // on. A permission taken away shows off and leaves the account's settings alone.
  const latestTurnOn = useLatestRef(turnOn);
  const readPermission = useCallback(() => {
    void getNotificationPermissionGranted()
      .then((granted) => {
        if (!isCurrent()) return;
        if (granted && wanted.current !== null) return latestTurnOn.current(wanted.current);
        setPermissionGranted(granted);
      })
      .catch(() => {
        if (!isCurrent()) return;
        setPermissionGranted(false);
        onError();
      });
  }, [isCurrent, latestTurnOn, onError]);
  useEffect(() => {
    if (isCurrent()) readPermission();
  }, [isCurrent, readPermission]);
  useOnForeground(() => {
    if (isCurrent()) readPermission();
  }, Boolean(token));

  return { live, checking: permissionGranted === null, turningOn, turnOn };
}
