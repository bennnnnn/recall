import { getSessionGeneration } from "@/lib/auth/session";

/** The last call the API itself failed (a 5xx), with the sign-in session that made it. */
let failed: { requestId: string; generation: number } | null = null;

/** One the server answered: a call that never reached it has no log line to find. */
export function rememberFailedCall(requestId: string, generation: number): void {
  if (generation === getSessionGeneration()) failed = { requestId, generation };
}

/** The id for the email to support, or null: none yet, or another session's. */
export function lastFailedCall(): string | null {
  return failed?.generation === getSessionGeneration() ? failed.requestId : null;
}
