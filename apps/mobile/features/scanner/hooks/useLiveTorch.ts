import { useCallback, useEffect, useState } from "react";

/**
 * Whether the live camera has started, so the torch is asked for only once it runs.
 *
 * A torch set while the camera is still starting is dropped: after Retake the camera restarts
 * with the torch already "on", so the button showed a lit torch and there was no light
 * (owner, 2026-12-02). The torch follows the user's choice from the camera's own start signal,
 * never a timer: a slow start would be lit too early and dropped again. A camera that never
 * starts is marked unavailable by `useScannerCamera`'s start timeout.
 */
export function useLiveTorch(live: boolean) {
  const [started, setStarted] = useState(false);

  useEffect(() => {
    if (!live) setStarted(false);
  }, [live]);

  const onCameraStarted = useCallback(() => setStarted(true), []);
  return { cameraStarted: live && started, onCameraStarted };
}
