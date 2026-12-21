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
