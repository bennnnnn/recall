import { ApiRequestError, isServiceUnavailable } from "@/lib/api/errorBody";
import { isGone } from "@/lib/api/gone";
import { noAnswerKey } from "@/lib/network/connectionLine";

/** Why a memory change did not happen, in the terms the person who asked needs. */
export type MemoryFailure =
  | "busy"
  | "empty"
  | "gone"
  | "limited"
  | "unavailable"
  | "unreachable"
  | "failed";

/** A memory change: done, or why not. */
export type MemoryChange = { ok: true } | { ok: false; failure: MemoryFailure };

/**
 * Reads a failed memory request. Every failure used to be one "couldn't be updated",
 * so a write that met another write looked broken (code-health audit CLAR-08). The server
 * names its refusals (DUP-10).
 */
export function memoryFailure(error: unknown): MemoryFailure {
  if (!(error instanceof ApiRequestError)) return "unreachable";
  if (error.code === "memory_busy") return "busy";
  // A fact edited down to no words (only dots, say): "Could not save memory. Try again." asked
  // for a retry the same text always fails.
  if (error.code === "memory_empty") return "empty";
  if (error.code === "rate_limited") return "limited";
  // Recall down: a Redis outage said "Too many memory changes" or "being updated" (the write lock).
  if (isServiceUnavailable(error)) return "unavailable";
  if (isGone(error)) return "gone";
  return "failed";
}

const FAILURE_KEYS: Record<Exclude<MemoryFailure, "failed" | "unreachable">, string> = {
  busy: "memory.busy",
  empty: "memory.edit_empty",
  gone: "memory.document_gone",
  limited: "memory.limited",
  unavailable: "common.service_unavailable",
};

/** What to say: the failure's own words, else the action's ("Couldn't clear this page. Try
 * again."). No answer checks the connection first (`noAnswerKey`): offline, the page says so. */
export async function memoryFailureKey(failure: MemoryFailure, actionKey: string): Promise<string> {
  if (failure === "unreachable") return noAnswerKey();
  return failure === "failed" ? actionKey : FAILURE_KEYS[failure];
}
