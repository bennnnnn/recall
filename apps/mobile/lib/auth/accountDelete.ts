import { isServiceUnavailable } from "@/lib/api/errorBody";

/** The server's word that the account no longer exists (`core/deps.py`). */
export const ACCOUNT_DELETED_CODE = "account_deleted";

/**
 * Whether the delete is done: the retry after a reply that never arrived finds the account
 * gone. Only the server's own `account_deleted` says so. Any 401 used to: a session ended
 * on another phone, or a token that expired with its refresh, said "deleted" and signed the
 * user out of an account that was still there.
 */
export function isAccountDeleteComplete(error: unknown): boolean {
  if (typeof error !== "object" || error === null || !("status" in error) || !("code" in error)) {
    return false;
  }
  return error.status === 401 && error.code === ACCOUNT_DELETED_CODE;
}

/** Why a delete did not happen. */
export type AccountDeleteFailure = "unavailable" | "failed";

/**
 * A refused delete: Recall could not serve it for now (its 503 `unavailable`, refused with
 * nothing deleted and still signed in when Redis or the database fails before the account's
 * rows are deleted, or a gateway's 502/503/504), or anything else.
 */
export function accountDeleteFailure(error: unknown): AccountDeleteFailure {
  return isServiceUnavailable(error) ? "unavailable" : "failed";
}

/** The line a refused delete says: try again in a moment, or that it failed. */
export function accountDeleteFailureKey(failure: AccountDeleteFailure): string {
  return failure === "unavailable" ? "common.service_unavailable" : "settings.delete_failed";
}
