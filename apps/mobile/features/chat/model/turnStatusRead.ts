import type { useAccountSession } from "@/contexts/accountSession";
import { api } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { waitForRecovery } from "@/lib/network/recovery";

// The provider keeps the session stable across token rotations and chat switches.
// A restored draft can become a pending reply, then an opened-chat follow-up.
type Session = ReturnType<typeof useAccountSession>;
const deadlines = new WeakMap<Session, Map<string, number>>();

export async function readTurnStatus(
  session: Session, token: string, chat: string, client: string, signal: AbortSignal,
) {
  const key = JSON.stringify([chat, client]);
  const waits = deadlines.get(session);
  while (!signal.aborted) {
    const remaining = (waits?.get(key) ?? 0) - Date.now();
    if (remaining <= 0) break;
    await waitForRecovery(0, signal, remaining);
  }
  if (signal.aborted) throw new Error("Turn lookup cancelled");
  waits?.delete(key);
  try {
    return await api.turnStatus(session.getToken() ?? token, chat, client, signal);
  } catch (error) {
    if (error instanceof ApiRequestError && error.retryAfterMs) {
      const current = deadlines.get(session) ?? new Map<string, number>();
      const now = Date.now();
      for (const [id, until] of current) if (until <= now) current.delete(id);
      current.set(key, Math.max(current.get(key) ?? 0, now + error.retryAfterMs));
      deadlines.set(session, current);
    }
    throw error;
  }
}

/** Restored sends this session already found unsent: `false` surely (the server refused it),
 * `true` uncertain (no answer in time). Reopening the chat offers Retry again without a second
 * round of checks. */
const settledRestores = new WeakMap<Session, Map<string, boolean>>();

export function settledRestore(session: Session, id: string): boolean | undefined {
  return settledRestores.get(session)?.get(id);
}

export function noteSettledRestore(session: Session, id: string, uncertain: boolean): void {
  const settled = settledRestores.get(session) ?? new Map<string, boolean>();
  settled.set(id, uncertain);
  settledRestores.set(session, settled);
}

/** Restored sends whose turn this session saw the server claim ("processing"): its later
 * "unknown" with nothing saved is a refusal. Kept across the restore checks' reruns. */
const claimedRestores = new WeakMap<Session, Set<string>>();

export function restoreClaimed(session: Session, id: string): boolean {
  return claimedRestores.get(session)?.has(id) ?? false;
}

export function noteRestoreClaim(session: Session, id: string): void {
  const claimed = claimedRestores.get(session) ?? new Set<string>();
  claimed.add(id);
  claimedRestores.set(session, claimed);
}

/** A Retry sends it again: what this session found before (its verdict, the claim it saw) no
 * longer says where it is. */
export function forgetSettledRestore(session: Session, id: string): void {
  settledRestores.get(session)?.delete(id);
  claimedRestores.get(session)?.delete(id);
}
