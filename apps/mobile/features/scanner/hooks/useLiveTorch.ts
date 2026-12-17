import { useCallback, useEffect, useState } from "react";

/**
 * Whether the live camera has started, so the torch is asked for only once it runs.
 *
 * A torch set while the camera is still starting is dropped: after Retake the camera restarts
 * with the torch already "on", so the button showed a lit torch and there was no light
 * (owner, 2026-12-02). The torch follows the user's choice from the camera's own start signal,
 * never a timer: a slow start would be lit too early and dropped again. A restarted camera
 * waits for that signal as a newly opened one does (`useScannerCamera`): one that never
 * signals is called unavailable by the start timeout, and the torch stays unlit.
 */
export function useLiveTorch(live: boolean) {
  const [started, setStarted] = useState(false);

  useEffect(() => {
    if (!live) setStarted(false);
  }, [live]);

  const onCameraStarted = useCallback(() => setStarted(true), []);
  return { cameraStarted: live && started, onCameraStarted };
}
