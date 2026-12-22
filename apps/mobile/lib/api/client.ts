import { ApiRequestError, readErrorBody, readRetryAfter, UNAVAILABLE_STATUSES } from "@/lib/api/errorBody";
import { isAbortError } from "@/lib/api/abort";
import { abortError, cancelAsAbort, serverUnreachableError, untilAborted, withDeadline } from "@/lib/api/deadline";
import { getApiUrl } from "@/lib/config";
import {
  getRefreshToken,
  getSessionGeneration,
  requireTokenSession,
  SessionChangedError,
  setTokenPair,
} from "@/lib/auth/session";

import { reportConnectionAnswered, reportConnectionFailure } from "@/lib/api/connectionFailures";
import { newRequestId, REQUEST_ID_HEADER, responseRequestId } from "@/lib/api/requestId";
import { isRefusedApiPath } from "@/lib/api/path";
import { appVersionHeaders } from "@/lib/api/appVersionHeader";
import { shareRefresh } from "@/lib/api/refreshFlight";
import { accessTokenIssuedAtMs, accessTokenNeedsRefresh } from "@/lib/api/tokenExpiry";
import { noteServerDateHeader, noteServerTime } from "@/lib/api/serverClock";
import { CONSENT_REQUIRED_CODE, notifyConsentRequired } from "@/lib/api/consentRefusal";
import { ACCOUNT_DELETED_CODE } from "@/lib/auth/accountDelete";
import type { AuthResult, User } from "@/lib/api/types";
import { deviceSessionFields } from "@/lib/auth/deviceSession";
import { tokenSubject } from "@/lib/auth/tokenSubject";
import type { HeldValidator } from "@/lib/api/validatorFiles";
import { noteApiFailure, reportFailure } from "@/lib/sentry";

/** Why the server refused the session, when its 401 says: the account no longer exists. */
type UnauthorizedReason = typeof ACCOUNT_DELETED_CODE;

let onUnauthorized: ((reason?: UnauthorizedReason) => void) | null = null;
let onTokenRefresh: ((accessToken: string, user?: User) => void) | null = null;

export function setUnauthorizedHandler(fn: ((reason?: UnauthorizedReason) => void) | null): void {
  onUnauthorized = fn;
}

export function notifyUnauthorized(generation = getSessionGeneration(), reason?: UnauthorizedReason): void {
  if (generation === getSessionGeneration()) onUnauthorized?.(reason);
}

/** A refusal's code, from a clone of its body (the caller reads its own copy for the error it
 * throws). None for a body that cannot be read: an ordinary refusal. */
async function refusalCode(response: Response): Promise<string | null> {
  try {
    return readErrorBody(await response.clone().text()).code;
  } catch (error) {
    reportFailure("refusal_body_unreadable", error);
    return null;
  }
}

/** A 401's own reason, read before the session ends (which would make the read stale). */
async function unauthorizedReason(response: Response): Promise<UnauthorizedReason | undefined> {
  return (await refusalCode(response)) === ACCOUNT_DELETED_CODE ? ACCOUNT_DELETED_CODE : undefined;
}

/** A 403 `consent_required` for this account opens the consent screen again. */
async function readConsentRefusal(response: Response, generation: number): Promise<void> {
  const code = await refusalCode(response);
  if (generation === getSessionGeneration() && code === CONSENT_REQUIRED_CODE) notifyConsentRequired();
}

export function setTokenRefreshHandler(
  fn: ((accessToken: string, user?: User) => void) | null,
): void {
  onTokenRefresh = fn;
}

function requireSession(generation: number): void {
  if (generation !== getSessionGeneration()) throw new SessionChangedError();
}

function requireNotAborted(signal?: AbortSignal | null): void {
  if (signal?.aborted) throw abortError();
}

/**
 * The server's time from an answer that cannot have come from the phone's HTTP cache: a POST,
 * PUT, PATCH or DELETE (the refresh and the sign-ins among them), or a 401. A GET may be a copy
 * the cache kept for a day (an attachment's file), whose `Date` would set the clock back by its
 * age and make an expired token look good.
 */
function noteServerDate(init: RequestInit, response: Response): void {
  const method = (init.method ?? "GET").toUpperCase();
  if ((method === "GET" || method === "HEAD") && response.status !== 401) return;
  noteServerDateHeader(responseHeader(response, "date"));
}

export const AUTH_FETCH_TIMEOUT_MS = 15_000;

/** A fetch outside a session (sign-in, sign-out) that gives up after 15 s without
 * headers; `init.signal` aborts it too. The caller bounds the body it reads. It carries
 * a call id like every call to the API (`requestId.ts`). */
export async function fetchWithTimeout(url: string, init: RequestInit): Promise<Response> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), AUTH_FETCH_TIMEOUT_MS);
  const forwardAbort = () => controller.abort();
  init.signal?.addEventListener("abort", forwardAbort, { once: true });
  if (init.signal?.aborted) controller.abort();
  const headers = {
    ...(init.headers as Record<string, string> | undefined),
    [REQUEST_ID_HEADER]: newRequestId(),
    ...appVersionHeaders(),
  };
  try {
    const response = await fetch(url, { ...init, headers, signal: controller.signal });
    noteServerDate(init, response);
    return response;
  } catch (error) {
    if (isAbortError(cancelAsAbort(error, controller.signal))) throw serverUnreachableError();
    throw error;
  } finally {
    clearTimeout(timeout);
    init.signal?.removeEventListener("abort", forwardAbort);
  }
}

let refreshInFlight: { generation: number; promise: Promise<string | null> } | null = null;

/**
 * The access token this sign-in's last refresh returned. A 401 for a token it has
 * since replaced is sent again with it, not answered with a refresh of its own: on a
 * busy server the 401s of requests sent together land seconds apart, and each one
 * after the first refresh finished started another (six 401s, five refreshes).
 */
let lastRefreshed: { generation: number; token: string; user: User | null } | null = null;

/** This sign-in's refresh token was refused (401, or none stored): asking again cannot help. */
let refreshRejected: number | null = null;

/**
 * The account the refresh that issued `token` answered with, or null for any other token.
 * At launch an expired token is refreshed first, and that answer is the account /auth/me
 * would read: most launches come more than the token's hour after the last.
 */
export function refreshedAccount(token: string | null): User | null {
  const last = lastRefreshed;
  return token && last?.generation === getSessionGeneration() && last.token === token ? last.user : null;
}

/**
 * A refresh the server turned away with a `Retry-After` (its per-account limit's 429, a 503):
 * until then a request that needs one fails with that refusal instead of asking again.
 * Each request used to ask: ten refreshes in 20 s against a limit that said "60 s".
 */
let refreshRefused: { generation: number; until: number; error: ApiRequestError } | null = null;

/** A refused response as the error a caller throws, with its `Retry-After`. */
async function refusal(response: Response): Promise<ApiRequestError> {
  return new ApiRequestError(
    response.status,
    await response.text(),
    readRetryAfter(responseHeader(response, "retry-after")),
    responseRequestId(response),
  );
}

/** The token this sign-in's last refresh put in place of `token`, if it did. */
function replacedToken(token: string, generation: number): string | null {
  const last = lastRefreshed;
  return last?.generation === generation && last.token !== token ? last.token : null;
}

/**
 * A token for `token`, which is about to expire: the one the last refresh issued while that is
 * good, else a refresh (the shared one). Screens a launch mounted hold the stored token for a
 * moment after it was refreshed; each that asked then found no flight to join and refreshed it
 * again (two POST /auth/refresh at one launch in the 2026-11-08 feature test).
 */
function renewedToken(token: string, generation: number): Promise<string | null> {
  const replaced = replacedToken(token, generation);
  if (replaced && !accessTokenNeedsRefresh(replaced)) return Promise.resolve(replaced);
  // The last refresh's token already looked expired on arrival: the clock is not to be
  // trusted, so until the wait ends the token goes out as it is, and the server judges it
  // (a 401 still refreshes, once per request: `clockHoldsRefresh`).
  if (clockHoldsRefresh(token, generation)) return Promise.resolve(replaced ?? token);
  const held = clockDoubt?.generation === generation ? clockDoubt : null;
  return refreshAccessToken().then((fresh) => {
    if (generation === getSessionGeneration()) noteRefreshedToken(fresh, generation, held);
    return fresh;
  });
}

/**
 * A refresh asked for by the clock (a token that looks expired) whose new token looked expired
 * too: the phone's clock is off by more than the server's time told (no `Date` header, no
 * `iat`). Each such refresh doubles the wait before the clock may ask for another, from a
 * minute up to half an hour, so a bad clock can never loop against the server's refresh limit.
 * A token that looks good again clears it.
 */
const CLOCK_DOUBT_FIRST_WAIT_MS = 60_000;
const CLOCK_DOUBT_MAX_WAIT_MS = 30 * 60_000;
let clockDoubt: { generation: number; at: number; waitMs: number } | null = null;

function waitEnded(doubt: { at: number; waitMs: number }, now: number = Date.now()): boolean {
  const elapsed = now - doubt.at;
  // A clock moved back since makes the time negative: the wait is over.
  return elapsed < 0 || elapsed >= doubt.waitMs;
}

/** `renewedToken(token)` would send `token` (or the last one issued) as it is, refreshing
 * nothing: a request that gets a 401 for it may still refresh once. */
function clockHoldsRefresh(token: string, generation: number): boolean {
  const replaced = replacedToken(token, generation);
  if (replaced && !accessTokenNeedsRefresh(replaced)) return false;
  const held = clockDoubt?.generation === generation ? clockDoubt : null;
  return held !== null && !waitEnded(held);
}

function noteRefreshedToken(
  fresh: string | null,
  generation: number,
  held: { waitMs: number } | null,
): void {
  if (!fresh || !accessTokenNeedsRefresh(fresh)) {
    clockDoubt = null;
    return;
  }
  const waitMs = held ? Math.min(held.waitMs * 2, CLOCK_DOUBT_MAX_WAIT_MS) : CLOCK_DOUBT_FIRST_WAIT_MS;
  clockDoubt = { generation, at: Date.now(), waitMs };
}

/** One POST /auth/refresh: the new pair, or null when the server refused the token (401).
 * Any other failure throws; only a refused token may sign the user out. */
async function askForRefresh(refreshToken: string, signal: AbortSignal, generation: number): Promise<AuthResult | null> {
  const response = await fetchApi("/auth/refresh", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshToken, ...deviceSessionFields() }),
    signal,
  }, generation);
  if (response.status === 401) return null;
  if (!response.ok) throw await refusal(response);
  const data = (await response.json()) as AuthResult;
  if (!data || typeof data.access_token !== "string" || !data.access_token ||
    typeof data.refresh_token !== "string" || !data.refresh_token) {
    throw new Error("Raylem returned an invalid sign-in response. Please try again.");
  }
  return data;
}

/** Share refresh within one session. Only an absent/rejected refresh credential
 * returns null; outages and secure storage failures must not sign the user out.
 * One deadline covers the whole refresh, its body and secure storage included: a
 * stalled one used to hold every request behind it until the app was killed. At
 * the deadline it fails, and the next request starts a new one. */
async function refreshAccessToken(): Promise<string | null> {
  const generation = getSessionGeneration();
  if (refreshInFlight?.generation === generation) return refreshInFlight.promise;
  if (refreshRejected === generation) return null;
  const refused = refreshRefused;
  if (refused?.generation === generation && Date.now() < refused.until) throw refused.error;
  const promise = withDeadline(AUTH_FETCH_TIMEOUT_MS, null, async (signal) => {
    const refreshToken = await getRefreshToken();
    requireSession(generation);
    if (!refreshToken) {
      refreshRejected = generation;
      return null;
    }
    // Every copy of this module that read the same token joins one request (refreshFlight.ts).
    const data = await shareRefresh(refreshToken, signal, () => askForRefresh(refreshToken, signal, generation))
      .catch((error: unknown) => {
        if (error instanceof ApiRequestError && error.retryAfterMs) {
          refreshRefused = { generation, until: Date.now() + error.retryAfterMs, error };
        }
        throw error;
      });
    requireSession(generation);
    if (!data) {
      refreshRejected = generation;
      return null;
    }
    // The token was issued a moment ago: its `iat` is the server's clock now.
    const issuedAt = accessTokenIssuedAtMs(data.access_token);
    if (issuedAt !== null) noteServerTime(issuedAt);
    const saved = await setTokenPair(data.access_token, data.refresh_token, generation);
    requireSession(generation);
    if (!saved) throw new SessionChangedError();
    lastRefreshed = { generation, token: data.access_token, user: data.user ?? null };
    refreshRefused = null;
    onTokenRefresh?.(data.access_token, data.user);
    return data.access_token;
  }, serverUnreachableError);
  refreshInFlight = { generation, promise };
  try {
    return await promise;
  } finally {
    // An old account's completion must not release a newer account's refresh.
    if (refreshInFlight?.promise === promise) refreshInFlight = null;
  }
}

/**
 * `token`, or a refreshed one when it is about to expire: the same single-flight refresh
 * a request makes. A long-lived WebSocket kept the token it was made with, so a return
 * after an hour authenticated with an expired one and fell back to SSE for good
 * (code-health audit NET-12); it reads its token through this before it connects.
 */
export async function freshAccessToken(token: string | null): Promise<string | null> {
  if (!token || !accessTokenNeedsRefresh(token)) return token;
  const generation = getSessionGeneration();
  const refreshed = await renewedToken(token, generation);
  return generation === getSessionGeneration() ? (refreshed ?? token) : null;
}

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

export { accessTokenNeedsRefresh, ApiRequestError };

export function apiUrl(path: string) {
  return `${getApiUrl()}${path}`;
}

/**
 * `fetch` to our API. One that finds no API (no answer, or a 502, 503 or 504) asks the
 * connection check to look (lib/api/connectionFailures.ts); a cancel or a timeout, any other
 * status, and a request of an account signed out since do not. One answered (a 2xx or 304)
 * says when it was sent: sent after an outage was seen, it is the API back.
 */
async function fetchApi(path: string, init: RequestInit, generation: number): Promise<Response> {
  const sentAt = Date.now();
  const requestId = newRequestId();
  let unreachable = false;
  let answered = false;
  let status: number | null = null;
  try {
    const headers = {
      ...(init.headers as Record<string, string> | undefined),
      [REQUEST_ID_HEADER]: requestId,
      ...appVersionHeaders(),
    };
    const response = await fetch(apiUrl(path), { ...init, headers });
    noteServerDate(init, response);
    status = response.status;
    unreachable = UNAVAILABLE_STATUSES.has(response.status);
    answered = response.ok || response.status === 304;
    return response;
  } catch (error) {
    unreachable = !init.signal?.aborted && !isAbortError(error);
    // A cancel or a deadline is an AbortError to every caller, whatever the fetch called it.
    throw cancelAsAbort(error, init.signal);
  } finally {
    if (unreachable && generation === getSessionGeneration()) reportConnectionFailure();
    if (answered) reportConnectionAnswered(sentAt);
    // A call the API failed (no answer, or a 5xx) leaves a crumb with its id: the next
    // report sent says which call it was. An expected refusal (401, 404, 409) does not.
    else if (unreachable || (status !== null && status >= 500)) {
      noteApiFailure(init.method ?? "GET", path, status, requestId);
    }
  }
}

export async function request<T>(
  path: string,
  // Null only for a route that needs no sign-in (a shared link's copy).
  token: string | null,
  init?: RequestInit,
  allowRefresh = true,
  timeoutMs = 30_000,
): Promise<T> {
  const generation = getSessionGeneration();
  return withDeadline(timeoutMs, init?.signal, async (signal) => {
    const response = await requestRaw(path, token, {
      ...init,
      signal,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    }, allowRefresh, timeoutMs);
    if (!response.ok) throw await refusal(response);
    const data = response.status === 204 ? undefined : await response.json();
    requireSession(generation);
    return data as T;
  });
}

/**
 * Reads the server answers with an ETag (the to-do list, the chat list, a chat's newest
 * messages, memory's pages, the signed-in devices, the profile): the reply is kept, and the next read of the same path sends its
 * ETag back, so an unchanged list costs a 304 and no body (code-health audit NET-16).
 * Only this sign-in's replies are used. Each is kept on disk too, for the account that
 * read it (`validatorFiles.ts`): the first read of a path after a launch sends the ETag
 * of the body it holds, so an unchanged list is a 304 then as well.
 */
const MAX_REVALIDATED = 40;
const revalidated = new Map<string, { generation: number; etag: string; data: unknown }>();

function responseHeader(response: Response, name: string): string | null {
  // Test doubles and some transports have no headers object.
  return typeof response.headers?.get === "function" ? response.headers.get(name) : null;
}

export async function requestRevalidated<T>(
  path: string,
  token: string,
  init?: RequestInit,
  timeoutMs = 30_000,
): Promise<T> {
  const generation = getSessionGeneration();
  const account = tokenSubject(token);
  const kept = await heldFor(path, account, generation);
  // Taken before the read: a chat deleted while it is out keeps no page on disk.
  const mark = account ? (await validatorFiles())?.deletesSoFar() ?? 0 : 0;
  return withDeadline(timeoutMs, init?.signal, async (signal) => {
    const response = await requestRaw(path, token, {
      ...init,
      signal,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
        ...(kept ? { "If-None-Match": kept.etag } : {}),
      },
    }, true, timeoutMs);
    requireSession(generation);
    if (response.status === 304 && kept) {
      keepRevalidated(path, kept);
      return kept.data as T;
    }
    if (!response.ok) throw await refusal(response);
    const data = (await response.json()) as T;
    requireSession(generation);
    const etag = responseHeader(response, "etag");
    revalidated.delete(path);
    if (etag) keepRevalidated(path, { generation, etag, data });
    if (account) void validatorFiles().then((files) => files?.writeHeldValidator(account, path, etag ? { etag, data } : null, mark));
    return data;
  });
}

/** `held` as the newest of `revalidated`, which keeps at most `MAX_REVALIDATED` (one read from disk included). */
function keepRevalidated(path: string, held: { generation: number; etag: string; data: unknown }): void {
  revalidated.delete(path);
  revalidated.set(path, held);
  while (revalidated.size > MAX_REVALIDATED) {
    revalidated.delete(revalidated.keys().next().value as string);
  }
}

/** The disk store, loaded with the first read that has an account to keep it for. */
let validatorFilesLoad: Promise<typeof import("@/lib/api/validatorFiles") | null> | null = null;
function validatorFiles(): Promise<typeof import("@/lib/api/validatorFiles") | null> {
  validatorFilesLoad ??= import("@/lib/api/validatorFiles").catch((error: unknown) => {
    reportFailure("validator_file", error);
    return null;
  });
  return validatorFilesLoad;
}

/** The body and ETag this sign-in holds for `path`: read this run, else kept on disk. */
async function heldFor(
  path: string,
  account: string | null,
  generation: number,
): Promise<{ generation: number; etag: string; data: unknown } | undefined> {
  const held = revalidated.get(path);
  if (held?.generation === generation) return held;
  if (!account) return undefined;
  const files = await validatorFiles();
  const disk: HeldValidator | null = files ? await files.readHeldValidator(account, path) : null;
  return disk && generation === getSessionGeneration() ? { generation, ...disk } : undefined;
}

const EXPORT_TIMEOUT_MS = 120_000;

export async function fetchExportText(
  token: string,
  allowRefresh = true,
  signal?: AbortSignal,
): Promise<string> {
  const generation = getSessionGeneration();
  return withDeadline(EXPORT_TIMEOUT_MS, signal, async (deadline) => {
    const response = await requestRaw("/auth/me/export", token, {
      headers: { Accept: "application/json" },
      signal: deadline,
    }, allowRefresh, EXPORT_TIMEOUT_MS);
    if (!response.ok) throw await refusal(response);
    const text = await response.text();
    requireSession(generation);
    return text;
  });
}

const NO_SUCH_ITEM = JSON.stringify({ detail: { code: "not_found", message: "Not found." } });

/** Single authenticated fetch boundary for JSON, downloads, and SSE. Raw
 * responses keep their bodies unread; auth recovery always happens here. */
export async function requestRaw(
  path: string,
  token: string | null,
  init?: RequestInit,
  allowRefresh = true,
  timeoutMs = 30_000,
  retainStreamAbort = false,
): Promise<Response> {
  // An id that cannot be a path segment names no such item: refused here, never sent (path.ts).
  if (isRefusedApiPath(path)) throw new ApiRequestError(404, NO_SUCH_ITEM);
  if (token) requireTokenSession(token);
  const generation = getSessionGeneration();
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  const externalSignal = init?.signal ?? null;
  const onExternalAbort = () => controller.abort();
  externalSignal?.addEventListener("abort", onExternalAbort, { once: true });
  let streamingBodyReturned = false;
  /** The expired token this read asks the server about, when it is the one asking. */
  let asking: string | null = null;
  /** The server answered (below 500): its answer, not this call, settles the session. */
  let answered = false;
  try {
    requireNotAborted(externalSignal);
    let effectiveToken = token;
    let refreshAttempted = false;
    // Cold start used to mount every provider with an expired token, causing
    // /me, /home, /chats, /models, etc. to all send one doomed 401 before
    // joining the shared refresh. Join that same single-flight *before* any
    // authenticated request leaves the device when expiry is already known.
    // A refresh another request started keeps running for it; this one waits only
    // as long as its own deadline and its caller allow (code-health audit NET-17).
    if (effectiveToken && allowRefresh && accessTokenNeedsRefresh(effectiveToken)) {
      refreshAttempted = !clockHoldsRefresh(effectiveToken, generation);
      const refreshed = await untilAborted(renewedToken(effectiveToken, generation), controller.signal);
      requireSession(generation);
      requireNotAborted(controller.signal);
      if (refreshed) effectiveToken = refreshed;
      else if (isRead(init)) {
        const next = afterRefusal(effectiveToken, generation);
        if (next === "hold") return new Response(null, { status: 401 });
        if (next === "ask") asking = effectiveToken;
      }
    }

    const headers = { ...(init?.headers ?? {}) } as Record<string, string>;
    if (effectiveToken) headers.Authorization = `Bearer ${effectiveToken}`;
    const response = await fetchApi(path, { ...init, signal: controller.signal, headers }, generation);
    requireSession(generation);
    requireNotAborted(controller.signal);
    answered = response.status < 500;
    if (response.status === 401 && effectiveToken) {
      const replaced = allowRefresh ? replacedToken(effectiveToken, generation) : null;
      // Returned unawaited: an asking read's `finally` lets go of the question before the newer
      // token's try reaches its own refusal, so that try asks in its place.
      if (replaced) return requestRaw(path, replaced, init, true, timeoutMs, retainStreamAbort);
      if (allowRefresh && !refreshAttempted) {
        const refreshed = await untilAborted(refreshAccessToken(), controller.signal);
        requireSession(generation);
        requireNotAborted(controller.signal);
        if (refreshed) return requestRaw(path, refreshed, init, false, timeoutMs, retainStreamAbort);
      }
      notifyUnauthorized(generation, await unauthorizedReason(response));
    }
    if (response.status === 403) void readConsentRefusal(response, generation);
    streamingBodyReturned = retainStreamAbort && response.ok && response.body != null;
    return response;
  } finally {
    // SSE callers own one AbortController per stream. Keep forwarding Stop
    // after headers; the once-listener is released on abort or with that signal.
    if (!streamingBodyReturned) externalSignal?.removeEventListener("abort", onExternalAbort);
    clearTimeout(timeout);
    if (asking && askingWhy === generation) {
      askingWhy = null;
      if (!answered) unanswered(asking, generation, externalSignal?.aborted === true);
    }
  }
}

/** The session whose refused refresh one read is asking the server about. */
let askingWhy: number | null = null;

/**
 * The read asking why the refresh was refused ended with no answer, while the reads it held had
 * already failed (review of #3197). Its caller let go of it (a screen left): another read asks.
 * No answer, its deadline or a 5xx: the refusal already settled it, and the session ends with no
 * reason (its drafts kept).
 */
function unanswered(token: string, generation: number, callerLeft: boolean): void {
  if (callerLeft) askWhyRefused(token, generation);
  else notifyUnauthorized(generation);
}

/**
 * A read after the server refused the refresh. With `token` expired no read can succeed, and
 * every read waiting on that refresh used to go out, each for its own 401. One goes out
 * (`ask`): its own 401 ends the session with the server's reason (an account deleted from
 * another phone is told `account_deleted`, which the server gives an expired token, and its
 * drafts go). Every other read while it is out is answered here, nothing sent (`hold`). A
 * token in its last seconds is still sent (`send`), and so is any write the user asked for.
 */
function afterRefusal(token: string, generation: number): "send" | "ask" | "hold" {
  if (!accessTokenNeedsRefresh(token, undefined, 0)) return "send";
  if (askingWhy === generation) return "hold";
  askingWhy = generation;
  return "ask";
}

/** A request that only reads (a GET or a HEAD). */
function isRead(init?: RequestInit): boolean {
  const method = (init?.method ?? "GET").toUpperCase();
  return method === "GET" || method === "HEAD";
}

/**
 * A transfer's refresh was refused and no read is asking the server why: a read of the account
 * asks in its place (its 401 carries the reason, e.g. `account_deleted`, and ends the session;
 * a read already asking holds it). With no answer at all, the session ends with no reason, as a
 * transfer's own 401 ended it.
 */
function askWhyRefused(token: string, generation: number): void {
  void requestRaw("/auth/me", token).catch((error: unknown) => {
    if (!isAbortError(error)) notifyUnauthorized(generation);
  });
}

/**
 * Native transfers (a download straight to disk) cannot go through fetch, so
 * they borrow its auth recovery: a known-expired token refreshes first, and one
 * 401 refreshes and retries once. `send` gets the headers to attach and
 * resolves to the HTTP status it saw.
 */
export async function authorizeNativeTransfer(
  token: string | null,
  send: (headers: Record<string, string>) => Promise<number>,
  allowRefresh = true,
): Promise<number> {
  if (token) requireTokenSession(token);
  const generation = getSessionGeneration();
  let effectiveToken = token;
  let refreshAttempted = false;
  if (effectiveToken && allowRefresh && accessTokenNeedsRefresh(effectiveToken)) {
    refreshAttempted = !clockHoldsRefresh(effectiveToken, generation);
    const refreshed = await renewedToken(effectiveToken, generation);
    requireSession(generation);
    if (refreshed) effectiveToken = refreshed;
    else if (accessTokenNeedsRefresh(effectiveToken, undefined, 0)) {
      // A transfer cannot read the server's reason: one read asks it, and ends the session.
      if (askingWhy !== generation) askWhyRefused(effectiveToken, generation);
      return 401;
    }
  }
  const status = await send({
    [REQUEST_ID_HEADER]: newRequestId(),
    ...appVersionHeaders(),
    ...(effectiveToken ? { Authorization: `Bearer ${effectiveToken}` } : {}),
  });
  requireSession(generation);
  if (status === 401 && effectiveToken) {
    const replaced = allowRefresh ? replacedToken(effectiveToken, generation) : null;
    if (replaced) return authorizeNativeTransfer(replaced, send, true);
    if (allowRefresh && !refreshAttempted) {
      const refreshed = await refreshAccessToken();
      requireSession(generation);
      if (refreshed) return authorizeNativeTransfer(refreshed, send, false);
    }
    // Its 401 may say why (an account deleted on another phone), and a transfer cannot read it:
    // a read asks in its place (review of #3197).
    if (askingWhy !== generation) askWhyRefused(effectiveToken, generation);
  }
  return status;
}

/** Streaming counterpart to request; returns the raw event-stream response. */
export async function requestSse(
  path: string,
  token: string,
  body: Record<string, unknown>,
  signal?: AbortSignal,
  allowRefresh = true,
  timeoutMs = 30_000,
): Promise<Response> {
  return requestRaw(path, token, {
    method: "POST",
    signal,
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify(body),
  }, allowRefresh, timeoutMs, true);
}
