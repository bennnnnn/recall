/**
 * A live talk call's lease, kept renewed while the call runs. The server reserves a short
 * lease of the month's minutes at the mint and hangs the call up when one runs out unrenewed,
 * so a call whose end is never reported (the app killed, the phone off) costs at most one
 * lease (`POST /speech/live/renew`, apps/api modules/speech/live_call.py).
 */
import { liveTalkErrorGate, type LiveTalkGate } from "@/features/speech/model/liveTalkLogic";

/** Well inside the server's lease (`live_talk_lease_seconds`, 150 s): a missed renewal or two
 * (a slow network) still leaves time before the server hangs up. */
export const LIVE_TALK_RENEW_EVERY_MS = 60_000;

/** Refusals after which no renewal can succeed: the call is over, or its plan no longer allows
 * it. A rate limit or a network failure is tried again at the next turn. A spend limit never
 * ends a running call: it finishes its lease (owner, 2026-12-05). */
const ENDS_THE_CALL: ReadonlySet<LiveTalkGate> = new Set<LiveTalkGate>([
  "session_ended", "upgrade", "off",
]);

/**
 * Renew every `LIVE_TALK_RENEW_EVERY_MS` until the returned stop is called, or until a renewal
 * is refused for good: then `onEnded` hears why (once), and the call should hang up.
 */
export function keepLeaseRenewed(
  renew: () => Promise<unknown>,
  onEnded: (gate: LiveTalkGate) => void,
): () => void {
  let stopped = false;
  const timer = setInterval(() => {
    renew().catch((error: unknown) => {
      const gate = liveTalkErrorGate(error);
      if (stopped || !ENDS_THE_CALL.has(gate)) return;
      stop();
      onEnded(gate);
    });
  }, LIVE_TALK_RENEW_EVERY_MS);
  const stop = () => {
    stopped = true;
    clearInterval(timer);
  };
  return stop;
}
