import { useLayoutEffect, useState } from "react";

import { useAppActive } from "@/hooks/useAppActive";
import { useKeepAwakeWhile } from "@/hooks/useKeepAwakeWhile";

/** Longer than any picture takes (the server stops one at 120 s): past it the screen may sleep. */
export const PICTURE_AWAKE_MAX_MS = 150_000;

/**
 * Keeps the screen on while a picture is drawn (30 s to 2 minutes), for every way one is
 * asked for: the composer's, or the chat stream's. Only while the user can see it (`visible`:
 * the chat screen is in front) and the app is active, and never past `PICTURE_AWAKE_MAX_MS`.
 */
export function usePictureAwake(generating: boolean, visible: boolean): void {
  const active = useAppActive();
  const [expired, setExpired] = useState(false);
  useLayoutEffect(() => {
    if (!generating) return;
    setExpired(false);
    const timer = setTimeout(() => setExpired(true), PICTURE_AWAKE_MAX_MS);
    return () => clearTimeout(timer);
  }, [generating]);
  useKeepAwakeWhile("picture", generating && visible && active && !expired);
}
