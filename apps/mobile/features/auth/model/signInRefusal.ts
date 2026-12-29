import type { ApiRequestError } from "@/lib/api/client";

/**
 * A sign-in the server turned away, as the login screen words it. The screen showed the
 * server's English as it came, in every language ("Invalid Google ID token"); each refusal
 * now names a code (docs/fixtures/error_codes.json, modules/account/signin_refusals.py) and
 * `key` is the screen's own line for it.
 */
export class SignInRefusedError extends Error {
  constructor(readonly key: string) {
    super(key);
    this.name = "SignInRefusedError";
  }
}

export const SIGN_IN_GENERIC_KEY = "login.error_generic";

const UNREACHABLE_KEY = "common.unreachable";

/** No answer from the API (offline, a dropped connection, past the sign-in deadline). */
export function signInUnreachable(): SignInRefusedError {
  return new SignInRefusedError(UNREACHABLE_KEY);
}

/** A sign-in that got no answer: the login screen's connection line may already say why. */
export function isSignInUnreachable(error: unknown): boolean {
  return error instanceof SignInRefusedError && error.key === UNREACHABLE_KEY;
}
const UNAVAILABLE_KEY = "login.error_unavailable";
const RATE_LIMITED_KEY = "common.rate_limited";
const TOKEN_INVALID_KEY = "login.error_generic";

/** The line for each code `/auth/google`, `/auth/apple`, `/auth/dev` and the `/auth/email` routes refuse with. */
const CODE_KEYS: Readonly<Record<string, string>> = {
  sign_in_rate_limited: RATE_LIMITED_KEY,
  // The API's request limiter over its minute (core/rest_rate_limit.py): dev login passes it.
  rate_limited: RATE_LIMITED_KEY,
  sign_in_unavailable: UNAVAILABLE_KEY,
  // The API's own outage body (core/unavailable.py): the request limiter with Redis down
  // (dev login passes it), or any route's database or Redis.
  unavailable: UNAVAILABLE_KEY,
  google_unavailable: UNAVAILABLE_KEY,
  apple_unavailable: UNAVAILABLE_KEY,
  google_token_invalid: TOKEN_INVALID_KEY,
  apple_token_invalid: TOKEN_INVALID_KEY,
  apple_key_unknown: TOKEN_INVALID_KEY,
  google_email_unverified: "login.error_google_email_unverified",
  apple_email_unverified: "login.error_apple_email_unverified",
  google_email_missing: "login.error_google_email_missing",
  apple_email_missing: "login.error_apple_email_missing",
  apple_not_configured: "login.error_apple_not_configured",
  dev_auth_disabled: "login.error_dev_disabled",
  // A wrong email and a wrong password are one refusal.
  email_sign_in_failed: "login.error_email_credentials",
  // A day's wrong passwords, or an hour's sign-ups from one place.
  sign_in_try_later: "login.error_try_later",
  // A forgotten password's code (modules/account/email_code.py).
  email_code_wrong: "login.error_code_wrong",
  email_code_expired: "login.error_code_expired",
  email_code_unsent: "login.error_code_unsent",
  email_code_undeliverable: "login.error_email_undeliverable",
  // Past a window of an hour or a day: "Wait a minute" sent the user back to be refused again.
  email_code_limited: "login.error_code_limited",
};

/** A refusal that names no code: a gateway's 503 or 429 in front of the API. */
const STATUS_KEYS: Readonly<Record<number, string>> = {
  429: RATE_LIMITED_KEY,
  503: UNAVAILABLE_KEY,
};

/** The i18n key for a refused sign-in: its code's line, a code-less refusal's status line,
 * else the one generic line (a code this phone does not know yet included). */
export function signInRefusalKey(error: ApiRequestError): string {
  if (error.code !== null) return CODE_KEYS[error.code] ?? SIGN_IN_GENERIC_KEY;
  return STATUS_KEYS[error.status] ?? SIGN_IN_GENERIC_KEY;
}
