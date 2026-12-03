import { useCallback, useEffect, useState } from "react";

/** A camera that gives no start signal is lit this long after it is asked to run. */
const START_FALLBACK_MS = 1500;

/**
 * Whether the live camera has started, so the torch is asked for only once it runs.
 *
 * A torch set while the camera is still starting is dropped: after Retake the camera restarts
 * with the torch already "on", so the button showed a lit torch and there was no light
 * (owner, 2026-12-02). The torch now follows the user's choice from the moment the camera
 * reports it started (or, without that signal, shortly after it was asked to run).
 */
export function useLiveTorch(live: boolean) {
  const [started, setStarted] = useState(false);

  useEffect(() => {
    if (!live) {
      setStarted(false);
      return undefined;
    }
    const fallback = setTimeout(() => setStarted(true), START_FALLBACK_MS);
    return () => clearTimeout(fallback);
  }, [live]);

  const onCameraStarted = useCallback(() => setStarted(true), []);
  return { cameraStarted: live && started, onCameraStarted };
}
