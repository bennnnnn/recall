import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

import { getSessionGeneration } from "@/lib/auth/session";

/**
 * One view lifetime for navigation reads and sends. New chat advances it synchronously,
 * even on Home where the route's chat ID stays unset; adoption still names the new route.
 */
export function useChatViewVersion(routeChatId: string | undefined) {
  const session = getSessionGeneration();
  const viewRef = useRef({ version: 0 });
  const [revision, setRevision] = useState(0);
  const advance = useCallback(() => {
    viewRef.current.version += 1;
    setRevision((value) => value + 1);
  }, []);
  useLayoutEffect(() => {
    viewRef.current.version += 1;
  }, [session, routeChatId]);
  useEffect(() => () => {
    viewRef.current.version += 1;
  }, []);
  /** Whether the view open at the call is still the one open. */
  const now = useCallback(() => {
    const { version } = viewRef.current;
    return () => viewRef.current.version === version;
  }, []);
  return { ref: viewRef, revision, advance, now };
}
