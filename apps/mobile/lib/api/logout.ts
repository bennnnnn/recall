import { readRetryAfter } from "@/lib/api/errorBody";
import { apiUrl, fetchWithTimeout } from "@/lib/api/client";
import { responseHeader } from "@/lib/api/refusal";
import { reportFailure } from "@/lib/sentry";

/**
 * A logout answered with one of these was not done (the server timed out or limited the request),
 * and with no Retry-After waits this long before it is sent again. One table for both, so a status
 * never counts as not done without a wait (review of #3197): a 429 waits the server's limit
 * window; a 408 a little, as sent again after every answer it would meet the same slow server
 * back to back.
 */
const LOGOUT_RETRY_WAIT_MS = new Map([
  [408, 10_000],
  [429, 60_000],
]);

/** A logout's answer: `done`, or not, and then how long to wait before it is sent again (null:
 * at the next chance). */
type LogoutAnswer = { done: boolean; retryAfterMs: number | null };

/** `pushToken` is this device's Expo push token: the server forgets it with the session, so
 * the signed-out account's reminders stop reaching this lock screen. Not done when it should be
 * sent again (no answer, a 5xx, a 408 or a 429: lib/auth/pendingLogout.ts keeps it; a 429 or a
 * 408 waits out its Retry-After, or a default); any other 4xx, which no retry changes, is done. */
export async function logoutSession(
  token: string,
  refreshToken: string | null,
  pushToken: string | null = null,
): Promise<LogoutAnswer> {
  try {
    const response = await fetchWithTimeout(apiUrl("/auth/logout"), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({
        refresh_token: refreshToken,
        ...(pushToken ? { expo_push_token: pushToken } : {}),
      }),
    });
    const fallback = LOGOUT_RETRY_WAIT_MS.get(response.status);
    const done = response.status < 500 && fallback === undefined;
    const limited = fallback === undefined
      ? null
      : readRetryAfter(responseHeader(response, "retry-after")) ?? fallback;
    return { done, retryAfterMs: limited };
  } catch (error) {
    reportFailure("sign_out", error); // No answer (offline, a timeout) is routine: not reported.
    return { done: false, retryAfterMs: null };
  }
}
