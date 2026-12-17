import { useCallback, useEffect, useRef, useState } from "react";

import { AUTO_CAPTURE_HOLD_MS, autoCaptureArmed } from "@/features/scanner/model/autoCapture";

type Args = {
  /** Everything but the read allows a shot now: the camera runs, no still, nothing in flight, a solving tab. */
  enabled: boolean;
  /** The live frame's steady text, or null while it holds none. */
  steadyText: string | null;
  /** Whether a finger is on the frame now (a drag, a resize, a pinch): the shot waits for it. */
  held: () => boolean;
  /** The shutter's own capture. */
  capture: () => void;
  /** Changes when the last shot no longer counts: the scanner opened again, or another tab. */
  resetKey: string;
};

/**
 * Takes the shot once the live frame has held a problem steady for `AUTO_CAPTURE_HOLD_MS`.
 * `counting` is true while it waits, so the shutter can show the shot coming. Every shot goes
 * through `shoot`, the shutter's too, which notes the text it took: the same text never takes
 * a second shot by itself, so Retake is not followed by the same picture again.
 */
export function useAutoCapture({ enabled, steadyText, held, capture, resetKey }: Args) {
  const [lastShotText, setLastShotText] = useState<string | null>(null);
  // A shutter shot taken before the frame held anything steady: what it took is unknown.
  const [unreadShot, setUnreadShot] = useState(false);
  const [shotKey, setShotKey] = useState(resetKey);
  if (shotKey !== resetKey) {
    setShotKey(resetKey);
    setLastShotText(null);
    setUnreadShot(false);
  }
  // After Retake that shot's problem is taken to be the first one the frame holds steady, so it
  // waits for the shutter like any retaken problem; a different one after it is taken by itself.
  if (unreadShot && enabled && steadyText) {
    setUnreadShot(false);
    setLastShotText(steadyText);
  }
  const counting = enabled && !unreadShot && autoCaptureArmed(steadyText, lastShotText);

  const shoot = useCallback(() => {
    setLastShotText(steadyText);
    setUnreadShot(!steadyText);
    capture();
  }, [capture, steadyText]);
  const shootRef = useRef(shoot);
  useEffect(() => {
    shootRef.current = shoot;
  }, [shoot]);

  useEffect(() => {
    if (!counting) return undefined;
    let timer: ReturnType<typeof setTimeout>;
    const fire = () => {
      // A finger on the frame is still aiming: wait as long again.
      if (held()) {
        timer = setTimeout(fire, AUTO_CAPTURE_HOLD_MS);
        return;
      }
      shootRef.current();
    };
    timer = setTimeout(fire, AUTO_CAPTURE_HOLD_MS);
    return () => clearTimeout(timer);
  }, [counting, held]);

  return { counting, shoot };
}
