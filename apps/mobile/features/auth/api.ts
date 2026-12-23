/** Sign-in with Google, Apple, an emailed code, the store-review email account, or dev auth, and the consent asked of an account without it.
 * Session refresh lives in lib/api/client.ts. */
import {
  ApiRequestError,
  apiUrl,
  AUTH_FETCH_TIMEOUT_MS,
  fetchWithTimeout,
  request,
} from "@/lib/api/client";
import { withDeadline } from "@/lib/api/deadline";
import { UNAVAILABLE_STATUSES } from "@/lib/api/errorBody";
import { responseRequestId } from "@/lib/api/requestId";
import type { AuthResult, User } from "@/lib/api/types";
import {
  AccountExistsError,
  accountExistsProvider,
} from "@/features/auth/model/accountExists";
import {
  SignInRefusedError,
  signInRefusalKey,
  signInUnreachable,
} from "@/features/auth/model/signInRefusal";
import { deviceSessionFields } from "@/lib/auth/deviceSession";
import i18n from "@/lib/i18n";

/**
 * Every sign-in starts from a button on the sign-in page, under the line saying that
 * continuing agrees to the Terms and Privacy Policy, and that outside AI services, named,
 * answer the user's chats (`login.agree_line`): the tap is the
 * account's AI-data consent, and the server records it with the sign-in, so the reply comes
 * back agreed. Only those buttons call these functions, and the email sheet, which repeats
 * the line above its own Sign in (`EmailSignInSheet.tsx`). The page's language goes with it:
 * a new account starts in it (the server keeps an existing account's own).
 */
function signInFields(): { ai_data_consent: true; locale: string } {
  return { ai_data_consent: true, locale: i18n.language || "en" };
}

/** A refused sign-in, read by its code: never the server's English (signInRefusal.ts). */
async function loginFailure(response: Response): Promise<Error> {
  const refused = new ApiRequestError(
    response.status,
    await response.text(),
    null,
    responseRequestId(response),
  );
  const provider = accountExistsProvider(refused);
  if (provider) return new AccountExistsError(provider);
  // A gateway's 502–504 with no code of the API's (a deploy, the proxy): no answer from Raylem,
  // as the client and the chat count it, so the screen's connection line may already say why.
  if (!refused.code && UNAVAILABLE_STATUSES.has(refused.status)) return signInUnreachable();
  return new SignInRefusedError(signInRefusalKey(refused));
}

/** One sign-in call and the reading of its reply, under one deadline: the headers'
 * timer alone left a stalled body spinning the sign-in button (code-health audit NET-17).
 * No answer in time, or none at all, is `signInUnreachable`: its English was shown. */
function signIn<T = AuthResult>(
  path: string,
  body: Record<string, unknown>,
  read: (response: Response) => Promise<T>,
  timeoutMs = AUTH_FETCH_TIMEOUT_MS,
): Promise<T> {
  return withDeadline(
    timeoutMs,
    null,
    async (signal) => {
      let response: Response;
      try {
        response = await fetchWithTimeout(apiUrl(path), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
          signal,
        }, timeoutMs);
      } catch {
        throw signInUnreachable();
      }
      return read(response);
    },
    signInUnreachable,
  );
}

export function loginWithGoogle(idToken: string): Promise<AuthResult> {
  const body = {
    id_token: idToken,
    ...signInFields(),
    ...deviceSessionFields(),
  };
  return signIn("/auth/google", body, async (response) => {
    if (!response.ok) throw await loginFailure(response);
    return (await response.json()) as AuthResult;
  });
}

export function loginWithApple(
  idToken: string,
  name: string | null,
  nonce: string,
): Promise<AuthResult> {
  const body = {
    id_token: idToken,
    name: name ?? null,
    nonce,
    ...signInFields(),
    ...deviceSessionFields(),
  };
  return signIn("/auth/apple", body, async (response) => {
    if (!response.ok) throw await loginFailure(response);
    return (await response.json()) as AuthResult;
  });
}

export function loginWithDev(
  email = "dev@recall.local",
  name = "bini",
): Promise<AuthResult> {
  const body = {
    email,
    name,
    ...signInFields(),
    ...deviceSessionFields(),
  };
  return signIn("/auth/dev", body, async (response) => {
    if (!response.ok) throw await loginFailure(response);
    return (await response.json()) as AuthResult;
  });
}

/** What signs in with an email: the code the server emailed (`POST /auth/email/code`), or the
 * store-review account's password (`POST /auth/email`, the one address the server asks it of). */
export type EmailSecret = { code: string } | { password: string };

export function loginWithEmail(email: string, secret: EmailSecret): Promise<AuthResult> {
  const body = {
    email,
    ...secret,
    ...signInFields(),
    ...deviceSessionFields(),
  };
  return signIn("code" in secret ? "/auth/email/code" : "/auth/email", body, async (response) => {
    if (!response.ok) throw await loginFailure(response);
    return (await response.json()) as AuthResult;
  });
}

/** What the phone asks next, and whether this start sent a code (false: the last code sent
 * still works, and none was sent now). */
type EmailStart = { next: "code" | "password"; sent: boolean };

/** The start waits on the email provider (at most 15 s, the server's
 * `RESEND_TIMEOUT_SECONDS`, now the whole call's bound) after its account and store reads:
 * the 15 s every sign-in call has ended first, showing "unreachable" for a code already in
 * the inbox (review of #3199). */
const EMAIL_START_DEADLINE_MS = 25_000;

/** Email sign-in's first step (`POST /auth/email/start`): the server emails a code to the
 * account at `email` (or tells an address with no account so), and says what to ask next:
 * the code, or, for the store-review address only, its password. */
export function startEmailSignIn(email: string): Promise<EmailStart> {
  const body = { email, locale: i18n.language || "en" };
  return signIn("/auth/email/start", body, async (response) => {
    if (!response.ok) throw await loginFailure(response);
    const answer = (await response.json()) as { next?: unknown; sent?: unknown };
    const next = answer.next === "password" ? "password" : "code";
    // Only a plain "not sent" says so: any other answer was a send, as before the field.
    return { next, sent: next === "code" && answer.sent !== false };
  }, EMAIL_START_DEADLINE_MS);
}

/** Record that an account without the agreement (one from before sign-in recorded it)
 * agreed on the consent screen; the server stamps the time. */
export function agreeToAiDataSharing(token: string): Promise<User> {
  return setAiDataSharing(token, true);
}

function setAiDataSharing(token: string, agreed: boolean): Promise<User> {
  return request<User>("/auth/me", token, {
    method: "PATCH",
    body: JSON.stringify({ ai_data_consent: agreed }),
  });
}
