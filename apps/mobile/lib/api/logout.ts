import { readRetryAfter } from "@/lib/api/errorBody";
import { apiUrl, fetchWithTimeout, responseHeader } from "@/lib/api/client";
import { reportFailure } from "@/lib/sentry";

/** A logout answered with these was not done: the server timed out or limited the request. */
const LOGOUT_RETRY_STATUSES = new Set([408, 429]);
/** A limited logout with no Retry-After waits as long as the server's limit window. */
const LOGOUT_LIMITED_WAIT_MS = 60_000;

/** A logout's answer: `done`, or not, and then how long to wait before it is sent again (null:
 * at the next chance). */
type LogoutAnswer = { done: boolean; retryAfterMs: number | null };

/** `pushToken` is this device's Expo push token: the server forgets it with the session, so
 * the signed-out account's reminders stop reaching this lock screen. Not done when it should be
 * sent again (no answer, a 5xx, a 408 or a 429: lib/auth/pendingLogout.ts keeps it; a 429 waits
 * out its Retry-After); any other 4xx, which no retry changes, is done. */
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
    const done = response.status < 500 && !LOGOUT_RETRY_STATUSES.has(response.status);
    const limited = response.status === 429
      ? readRetryAfter(responseHeader(response, "retry-after")) ?? LOGOUT_LIMITED_WAIT_MS
      : null;
    return { done, retryAfterMs: limited };
  } catch (error) {
    reportFailure("sign_out", error); // No answer (offline, a timeout) is routine: not reported.
    return { done: false, retryAfterMs: null };
  }
}
