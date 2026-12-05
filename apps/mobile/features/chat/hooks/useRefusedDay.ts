import { useCallback, useEffect, useRef, useState } from "react";

import { useAuthOptional } from "@/contexts/AuthContext";
import { utcDayKey } from "@/lib/datetime/dayKey";
import { useLatestRef } from "@/lib/latestRef";
import { reportFailure } from "@/lib/sentry";

/**
 * The UTC day the server refused a send for the day's limit, on any plan. The server's word
 * outranks the plan this phone holds, which may be stale: a Pro that lapsed on another device
 * kept sending into refusals, each one a message with no reply (2026-12-04). So a refusal
 * turns Send off until the next UTC day, and the account is read again, so the banner, its
 * wording and the upgrade offer follow the server's plan.
 *
 * Only a new refusal counts: the same error still up the next day, or a token refresh renewing
 * `refreshUser`, must not turn a fresh day's Send off (review, 2026-12-04). A move up to a paid
 * plan lifts it at once: the refused limit was the old plan's.
 */
export function useRefusedDay({
  isPaid,
  refused,
  onRefused,
}: {
  isPaid: boolean;
  /** The chat's error is a refusal for the day's limit. */
  refused: boolean;
  /** Each new refusal, after it is counted. */
  onRefused: () => void;
}) {
  const [refusedDay, setRefusedDay] = useState<string | null>(null);
  const refreshUserRef = useLatestRef(useAuthOptional()?.refreshUser);
  const onRefusedRef = useLatestRef(onRefused);

  /** A refusal for the day's limit, the chat's or one said elsewhere (a picture's card refused
   * for the account's own ceiling): Send waits for the next UTC day, and the account is read. */
  const refuseDay = useCallback(() => {
    setRefusedDay(utcDayKey(new Date()));
    void refreshUserRef.current?.().catch((error: unknown) => reportFailure("plan_reread", error));
  }, [refreshUserRef]);

  const wasRefused = useRef(false);
  useEffect(() => {
    const fresh = refused && !wasRefused.current;
    wasRefused.current = refused;
    if (!fresh) return;
    refuseDay();
    onRefusedRef.current();
  }, [refused, onRefusedRef, refuseDay]);

  const wasPaid = useRef(isPaid);
  useEffect(() => {
    if (isPaid && !wasPaid.current) setRefusedDay(null);
    wasPaid.current = isPaid;
  }, [isPaid]);

  const clearRefusal = useCallback(() => setRefusedDay(null), []);
  return { refusedDay, clearRefusal, refuseDay };
}

/** Send back on (the next day, an upgrade): the refusal's banner goes with the limit. A Pro
 * bought after running out still read "resets at…" (review, 2026-12-04). */
export function useDismissWhenBack(outOfMessages: boolean, refused: boolean, dismiss: (() => void) | undefined) {
  const dismissRef = useLatestRef(dismiss);
  const wasOut = useRef(outOfMessages);
  useEffect(() => {
    if (wasOut.current && !outOfMessages && refused) dismissRef.current?.();
    wasOut.current = outOfMessages;
  }, [outOfMessages, refused, dismissRef]);
}
