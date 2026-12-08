/** Sign-in with Google, Apple, the store-review email account, or dev auth, and the consent asked of an account without it.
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
import { reportFailure } from "@/lib/sentry";

/**
 * Every sign-in starts from a button on the sign-in page, under the line saying that
 * continuing agrees that outside AI and search services answer the user's messages, files
 * and voice, and to the Terms and Privacy Policy (`login.agree_line`): the tap is the
 * account's AI-data consent, and the server records it with the sign-in, so the reply comes
 * back agreed. Only those buttons call these functions, and the store-review email sheet,
which repeats the line above its own Sign in (`EmailSignInSheet.tsx`). The page's language goes with it:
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
function signIn(
  path: string,
  body: Record<string, unknown>,
  read: (response: Response) => Promise<AuthResult>,
): Promise<AuthResult> {
  return withDeadline(
    AUTH_FETCH_TIMEOUT_MS,
    null,
    async (signal) => {
      let response: Response;
      try {
        response = await fetchWithTimeout(apiUrl(path), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
          signal,
        });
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

/** The store-review account's email and password (`POST /auth/email`; the server holds
 * the one account it accepts, and answers 404 while none is set). */
export function loginWithEmail(email: string, password: string): Promise<AuthResult> {
  const body = {
    email,
    password,
    ...signInFields(),
    ...deviceSessionFields(),
  };
  return signIn("/auth/email", body, async (response) => {
    if (!response.ok) throw await loginFailure(response);
    return (await response.json()) as AuthResult;
  });
}

/** Whether the store-review sign-in is on (`GET /auth/email`): true on a 204, false on a 404,
 * and null when the API gave no answer (offline, a timeout, a deploy's 5xx, the limiter's 429):
 * the login screen asks again then, so a reviewer who opened the app offline still gets the
 * link. An unexpected failure is reported (offline and timeouts never are, `reportFailure`). */
export async function emailSignInOffered(): Promise<boolean | null> {
  try {
    const response = await fetchWithTimeout(apiUrl("/auth/email"), { method: "GET" });
    if (response.status === 204) return true;
    return response.status === 404 ? false : null;
  } catch (error) {
    reportFailure("email_sign_in_offered", error);
    return null;
  }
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
