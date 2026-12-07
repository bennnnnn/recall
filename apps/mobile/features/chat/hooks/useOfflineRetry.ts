import { useCallback, useEffect, useRef, useState } from "react";

import { useNetwork } from "@/contexts/NetworkContext";

/** A check that found the connection back hands its retry to the screen within this; past
 * it (a newer probe found it down again), the retry goes: it never runs unseen, minutes later. */
const RETRY_WINDOW_MS = 10_000;

/**
 * An action the connection stopped (a send, a tapped line, a picture, the mic): nothing pops
 * up, the composer's connection line already says why (`lib/network/connectionLine.ts`), and
 * the words stay in the composer. The tap checks the connection at once; back online, the
 * stopped action runs, after the screen has seen the connection back (the action reads it from
 * the render). Still down, nothing more happens: the line stays until the connection returns.
 * Opening another chat drops the retry: it was that chat's.
 */
export function useOfflineRetry(chatId: string | null) {
  const { isOffline, recheck } = useNetwork();
  const pending = useRef<{ retry?: () => void } | null>(null);
  const [retryAt, setRetryAt] = useState(0);
  const ranFor = useRef(0);

  useEffect(() => {
    if (retryAt === 0 || isOffline || ranFor.current === retryAt) return;
    ranFor.current = retryAt;
    const retry = pending.current?.retry;
    pending.current = null;
    if (Date.now() - retryAt <= RETRY_WINDOW_MS) retry?.();
  }, [retryAt, isOffline]);

  useEffect(() => () => {
    pending.current = null;
  }, [chatId]);

  const notifyOfflineBlocked = useCallback((retry?: () => void) => {
    const mine = { retry };
    pending.current = mine;
    void recheck().then((next) => {
      if (pending.current !== mine) return; // Another chat opened, or a newer tap, meanwhile.
      if (next === "online") setRetryAt(Date.now());
      else pending.current = null;
    });
  }, [recheck]);

  return { notifyOfflineBlocked };
}
