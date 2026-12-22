import type { useAccountSession } from "@/contexts/accountSession";
import { api } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { setRecent } from "@/lib/cache/recentEntries";
import { waitForRecovery } from "@/lib/network/recovery";

// The provider keeps the session stable across token rotations and chat switches.
// A restored draft can become a pending reply, then an opened-chat follow-up.
type Session = ReturnType<typeof useAccountSession>;

/**
 * What this sign-in knows of one turn it checks: one ledger every follower of a turn reads and
 * writes (the dropped stream's, the restored send's, the pending reply's). Each kept its own
 * before, and each review round found a fact one learned that another missed (review of #3190).
 */
type TurnEntry = {
  /** The server's Retry-After for this turn's status read. */
  cooldownUntil: number;
  /** The server took the turn: its stream said `start` or `duplicate`, a token came, or a read
   * said "processing". Its later "unknown" with nothing saved is then a refusal. */
  claimSeen: boolean;
  /** A restored send found unsent: false surely (refused), true uncertain (no answer in time). */
  verdict?: boolean;
  /** Bumped when the message is sent again: what a check found before no longer holds. */
  epoch: number;
};

/** The turns a sign-in keeps: a long session checks many, and each kept its entry. */
const TURNS_KEPT = 200;
const ledgers = new WeakMap<Session, Map<string, TurnEntry>>();

function entryOf(session: Session, chat: string, client: string): TurnEntry {
  const ledger = ledgers.get(session) ?? new Map<string, TurnEntry>();
  ledgers.set(session, ledger);
  const key = JSON.stringify([chat, client]);
  const entry = ledger.get(key) ?? { cooldownUntil: 0, claimSeen: false, epoch: 0 };
  setRecent(ledger, key, entry, TURNS_KEPT);
  return entry;
}

/** The turn's status, after any cooldown the server asked for; a "processing" answer is noted. */
export async function readTurnStatus(
  session: Session, token: string, chat: string, client: string, signal: AbortSignal,
) {
  const entry = entryOf(session, chat, client);
  while (!signal.aborted) {
    const remaining = entry.cooldownUntil - Date.now();
    if (remaining <= 0) break;
    await waitForRecovery(0, signal, remaining);
  }
  if (signal.aborted) throw new Error("Turn lookup cancelled");
  try {
    const status = await api.turnStatus(session.getToken() ?? token, chat, client, signal);
    if (status.state === "processing") entry.claimSeen = true;
    return status;
  } catch (error) {
    if (error instanceof ApiRequestError && error.retryAfterMs) {
      entry.cooldownUntil = Math.max(entry.cooldownUntil, Date.now() + error.retryAfterMs);
    }
    throw error;
  }
}

/** The server took this turn, by its stream's word or a read's. */
export function claimSeen(session: Session, chat: string, client: string): boolean {
  return entryOf(session, chat, client).claimSeen;
}

/** The stream showed the server took the turn (`start`, `duplicate`, a token, a chat opened mid-turn). */
export function noteClaim(session: Session, chat: string, client: string): void {
  entryOf(session, chat, client).claimSeen = true;
}

/** Which sending of the message a check is about: a verdict is kept only for the same one. */
export function turnEpoch(session: Session, chat: string, client: string): number {
  return entryOf(session, chat, client).epoch;
}

/** A restored send this sign-in already found unsent, if it did (see `TurnEntry.verdict`). */
export function settledVerdict(session: Session, chat: string, client: string): boolean | undefined {
  return entryOf(session, chat, client).verdict;
}

/**
 * Keep a restored send's verdict, unless the message was sent again since the check began
 * (`epoch`): then the check's finding is stale, and false says to drop it.
 */
export function noteVerdict(session: Session, chat: string, client: string, uncertain: boolean, epoch: number): boolean {
  const entry = entryOf(session, chat, client);
  if (entry.epoch !== epoch) return false;
  entry.verdict = uncertain;
  return true;
}

/** Sent again (a Retry): what this sign-in found before (its verdict, the claim) no longer holds. */
export function forgetTurn(session: Session, chat: string, client: string): void {
  const entry = entryOf(session, chat, client);
  entry.verdict = undefined;
  entry.claimSeen = false;
  entry.epoch += 1;
}
