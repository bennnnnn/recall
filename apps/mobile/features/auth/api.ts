/** Sign-in with Google, Apple, or dev auth, and the consent each new account then gives.
 * Session refresh lives in lib/api/client.ts. */
import {
  ApiRequestError,
  apiUrl,
  AUTH_FETCH_TIMEOUT_MS,
  fetchWithTimeout,
  request,
} from "@/lib/api/client";
import { withDeadline } from "@/lib/api/deadline";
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
import { deviceSessionFields } from "@/lib/deviceSession";
import i18n from "@/lib/i18n";

/**
 * What every sign-in sends besides its credential: the sign-in page's language, so a new
 * account starts in it (the server keeps an existing account's own). Never the AI-data
 * consent: a sign-in is not that agreement (App Store 5.1.2(i) asks for one explicit step).
 * A new account agrees with one tap on the consent screen (`AiConsentScreen`), which the
 * consent gate opens until it has; an account that agreed before keeps its agreement.
 */
function signInFields(): { locale: string } {
  return { locale: i18n.language || "en" };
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
