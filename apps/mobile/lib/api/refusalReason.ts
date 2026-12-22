import { readErrorBody } from "@/lib/api/errorBody";
import { CONSENT_REQUIRED_CODE, notifyConsentRequired } from "@/lib/api/consentRefusal";
import { ACCOUNT_DELETED_CODE } from "@/lib/auth/accountDelete";
import { getSessionGeneration } from "@/lib/auth/session";
import { reportFailure } from "@/lib/sentry";

/** Why the server refused the session, when its 401 says: the account no longer exists. */
export type UnauthorizedReason = typeof ACCOUNT_DELETED_CODE;

/** A refusal's code, from a clone of its body (the caller reads its own copy for the error it
 * throws). None for a body that cannot be read: an ordinary refusal. A read the request's own
 * cancel or deadline cut off is no failure to report (review of #3197). */
async function refusalCode(response: Response, signal: AbortSignal): Promise<string | null> {
  try {
    return readErrorBody(await response.clone().text()).code;
  } catch (error) {
    if (!signal.aborted) reportFailure("refusal_body_unreadable", error);
    return null;
  }
}

/** A 401's own reason, read before the session ends (which would make the read stale). */
export async function unauthorizedReason(
  response: Response,
  signal: AbortSignal,
): Promise<UnauthorizedReason | undefined> {
  return (await refusalCode(response, signal)) === ACCOUNT_DELETED_CODE ? ACCOUNT_DELETED_CODE : undefined;
}

/** A 403 `consent_required` for this account opens the consent screen again. */
export async function readConsentRefusal(response: Response, generation: number, signal: AbortSignal): Promise<void> {
  const code = await refusalCode(response, signal);
  if (generation === getSessionGeneration() && code === CONSENT_REQUIRED_CODE) notifyConsentRequired();
}
