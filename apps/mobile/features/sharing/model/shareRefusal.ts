import { ApiRequestError } from "@/lib/api/errorBody";
import { isGone } from "@/lib/api/gone";

/** What a link the server would not make says, and whether Retry can work. */
export type ShareRefusal = { key: string; retry: boolean };

/** A failure asking again may clear (offline, a server error). */
export const SHARE_RETRYABLE: ShareRefusal = { key: "share.link_failed", retry: true };

/**
 * The refusal named by its code (docs/fixtures/error_codes.json): the account's links at the
 * cap (409 `share_limit`, apps/api modules/sharing/service.py) and the hour's links made (429
 * `share_rate_limited`) get no Retry, since asking again soon gets the same answer; the
 * request limiter's minute (429 `rate_limited`) keeps one. `check_chat`: a 404, which a
 * deleted chat and sharing switched off both answer (`require_share_links`), so the caller
 * reads the chat to tell them apart. Null: anything else, a failure worth retrying.
 */
export function shareRefusal(error: unknown): ShareRefusal | "check_chat" | null {
  if (!(error instanceof ApiRequestError)) return null;
  if (error.code === "share_limit") return { key: "share.link_limit", retry: false };
  if (error.code === "share_rate_limited") return { key: "share.link_rate_limited", retry: false };
  if (error.status === 429) return { key: "common.rate_limited", retry: true };
  if (isGone(error)) return "check_chat";
  return null;
}
