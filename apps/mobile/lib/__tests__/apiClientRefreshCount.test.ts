/**
 * How many times the phone asks /auth/refresh when many requests meet a refused
 * token at once: the server rotates the refresh token on each one, so a refresh
 * that was not needed is load at the worst moment and one more rotation to lose.
 */
import {
  ApiRequestError,
  authorizeNativeTransfer,
  freshAccessToken,
  refreshedAccount,
  request,
  requestRaw,
  setTokenRefreshHandler,
  setUnauthorizedHandler,
} from "@/lib/api/client";
import { readRetryAfter } from "@/lib/api/errorBody";
import fixture from "../../../../docs/fixtures/error_codes.json";

jest.mock("@/lib/config", () => ({ getApiUrl: () => "http://test.local" }));

let mockRefreshToken = "r0";
/** Each test is a sign-in of its own. */
let mockGeneration = 0;
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: () => mockGeneration,
  requireTokenSession: () => {},
  SessionChangedError: class extends Error {},
  getRefreshToken: async () => mockRefreshToken,
  setTokenPair: async (_access: string, refresh: string) => {
    mockRefreshToken = refresh;
    return true;
  },
}));

const jwt = (expSeconds: number, n: number) => `h.${btoa(JSON.stringify({ exp: expSeconds, n }))}.s`;
const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

type Server = {
  refreshes: number;
  signedOut: number;
  /** Tokens the server takes; a refresh adds the one it issues. */
  valid: Set<string>;
  /** The session is revoked: refresh answers 401. */
  revoked: boolean;
};

/** A server that answers each request after `latency(n)` ms and a refresh after 80 ms. */
function serve(latency: (n: number) => number): Server {
  const server: Server = { refreshes: 0, signedOut: 0, valid: new Set(), revoked: false };
  let n = 0;
  setUnauthorizedHandler(() => { server.signedOut += 1; });
  globalThis.fetch = jest.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    if (String(url).endsWith("/auth/refresh")) {
      server.refreshes += 1;
      await wait(80);
      if (server.revoked) return new Response("", { status: 401 });
      const token = jwt(Date.now() / 1000 + 3600, server.refreshes);
      server.valid.add(token);
      return new Response(JSON.stringify({ access_token: token, refresh_token: `r${server.refreshes}` }));
    }
    const token = (init?.headers as Record<string, string>).Authorization?.slice("Bearer ".length) ?? "";
    await wait(latency(n++));
    return new Response(server.valid.has(token) ? "{}" : "", { status: server.valid.has(token) ? 200 : 401 });
  }) as typeof fetch;
  return server;
}

beforeEach(() => {
  jest.useFakeTimers();
  mockGeneration += 1;
  mockRefreshToken = "r0";
  setTokenRefreshHandler(null);
});

afterEach(() => {
  jest.useRealTimers();
});

it("refreshes once when six requests meet a refused token and their 401s land 1.5 s apart", async () => {
  // The phone's clock is behind the server's: the token looks good here, the server refuses it.
  const server = serve((n) => [20, 60, 150, 400, 800, 1500][n] ?? 30);
  const token = jwt(Date.now() / 1000 + 600, 0);
  const all = Promise.allSettled(["/a", "/b", "/c", "/d", "/e", "/f"].map((path) => request(path, token)));
  await jest.advanceTimersByTimeAsync(5_000);
  expect((await all).map((result) => result.status)).toEqual(Array(6).fill("fulfilled"));
  expect(server.refreshes).toBe(1);
  expect(server.signedOut).toBe(0);
});

it("refreshes once more, then signs out, when the server refuses the refreshed token too", async () => {
  const server = serve(() => 20);
  const refused = jwt(Date.now() / 1000 + 600, 0);
  const first = request("/a", refused).catch(() => null);
  await jest.advanceTimersByTimeAsync(1_000);
  await first;
  expect(server.refreshes).toBe(1);
  // Signed out everywhere from another device: every token and the refresh are refused.
  server.valid.clear();
  server.revoked = true;
  const late = request("/b", refused).catch((error: unknown) => error);
  await jest.advanceTimersByTimeAsync(2_000);
  await late;
  expect(server.refreshes).toBe(2);
  expect(server.signedOut).toBe(1);
});

it("downloads with the refreshed token when a native transfer's 401 lands after a refresh", async () => {
  const server = serve(() => 20);
  const token = jwt(Date.now() / 1000 + 600, 0);
  const json = request("/a", token);
  await jest.advanceTimersByTimeAsync(1_000);
  await json;
  const sent: string[] = [];
  const status = await authorizeNativeTransfer(token, async (headers) => {
    sent.push(headers.Authorization);
    return server.valid.has(headers.Authorization.slice("Bearer ".length)) ? 200 : 401;
  });
  expect(status).toBe(200);
  expect(sent).toHaveLength(2);
  expect(server.refreshes).toBe(1);
});

it("asks for a refresh the server refused with Retry-After: 60 once in that minute, then again", async () => {
  let refreshes = 0;
  globalThis.fetch = jest.fn(async (url: RequestInfo | URL) => {
    if (String(url).endsWith("/auth/refresh")) {
      refreshes += 1;
      await wait(30);
      const refusal = fixture.refresh_rate_limited;
      return new Response(JSON.stringify({ detail: refusal.detail }), {
        status: refusal.status,
        headers: { "Retry-After": "60" },
      });
    }
    return new Response("{}");
  }) as typeof fetch;
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const outcomes: unknown[] = [];
  // Two requests every 2 s for 20 s, each with the expired token.
  for (let tick = 0; tick < 10; tick++) {
    for (const path of ["/a", "/b"]) void request(path, expired).catch((error: unknown) => outcomes.push(error));
    await jest.advanceTimersByTimeAsync(2_000);
  }
  expect(refreshes).toBe(1);
  // Each request fails as the refused refresh did, with its code: every reader words
  // `rate_limited` (a chat said "Couldn't reach the server" for the English alone).
  expect(outcomes).toHaveLength(20);
  expect(outcomes.every((error) => error instanceof ApiRequestError && error.status === 429 && error.code === "rate_limited")).toBe(true);
  await jest.advanceTimersByTimeAsync(41_000);
  void request("/c", expired).catch(() => undefined);
  await jest.advanceTimersByTimeAsync(100);
  expect(refreshes).toBe(2);
});

it.each([
  ["60", 60_000],
  ["0", 0],
  ["86400", 300_000],
  ["soon", null],
  [null, null],
])("reads Retry-After %p as %p ms", (header, ms) => {
  expect(readRetryAfter(header)).toBe(ms);
});

it("reads a Retry-After date as the time until it", () => {
  const now = Date.parse("2026-10-24T12:00:00Z");
  expect(readRetryAfter("Sat, 24 Oct 2026 12:00:30 GMT", now)).toBe(30_000);
});

it("asks no more after the server refused the refresh token, in that sign-in", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  const expired = jwt(Date.now() / 1000 - 10, 0);
  for (const path of ["/a", "/b", "/c"]) {
    const done = request(path, expired).catch(() => undefined);
    await jest.advanceTimersByTimeAsync(500);
    await done;
  }
  expect(server.refreshes).toBe(1);
  expect(server.signedOut).toBe(3);
});

it("answers a launch with the account the refresh returned, for the token it issued only", async () => {
  serve(() => 20);
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const pending = freshAccessToken(expired);
  await jest.advanceTimersByTimeAsync(200);
  const fresh = await pending;
  // This fake server's refresh sends no account; a real one sends the /auth/me body.
  expect(fresh).not.toBe(expired);
  expect(refreshedAccount(fresh)).toBeNull();
  expect(refreshedAccount(expired)).toBeNull();
});

// What the handler noted as the refresh began comes back with its result: a profile changed
// since is newer than the one the refresh answers with.
it("hands the refresh handler back what it noted as the refresh began", async () => {
  serve(() => 20);
  // The profile's revision moves while /auth/refresh is out (a Settings save): the note must be
  // the value from before the request, not one read with the answer.
  let revision = 7;
  const served = globalThis.fetch;
  globalThis.fetch = jest.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    if (String(url).endsWith("/auth/refresh")) revision += 1;
    return served(url, init);
  }) as typeof fetch;
  const refreshed = jest.fn();
  const began = jest.fn(() => revision);
  setTokenRefreshHandler(refreshed, began);
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const done = request("/a", expired).catch(() => null);
  await jest.advanceTimersByTimeAsync(1_000);
  await done;
  expect(began).toHaveBeenCalledTimes(1);
  expect(refreshed).toHaveBeenCalledWith(expect.any(String), undefined, 7);
});

// Twenty reads waited on a refresh the server refused: each went out with the expired token for
// its own 401. None is sent: the first ends the session (answered 401), and the others find the
// session gone.
it("sends no read waiting on a refused refresh once its token has expired, and ends the session once", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  // As the app's handler does: the session's end starts a new session at once.
  setUnauthorizedHandler(() => {
    server.signedOut += 1;
    mockGeneration += 1;
  });
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const settled = Promise.allSettled(Array.from({ length: 20 }, (_, n) => requestRaw(`/r${n}`, expired, { method: n % 2 ? "HEAD" : "GET" })));
  await jest.advanceTimersByTimeAsync(1_000);
  const answers = await settled;
  expect(server.refreshes).toBe(1);
  const sent = (globalThis.fetch as jest.Mock).mock.calls.filter(([url]) => !String(url).endsWith("/auth/refresh"));
  expect(sent).toHaveLength(0);
  expect(answers.filter((answer) => answer.status === "fulfilled").map((answer) => answer.value.status)).toEqual([401]);
  expect(server.signedOut).toBe(1);
});

it("sends no native transfer waiting on a refused refresh once its token has expired", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const send = jest.fn(async () => 200);
  const status = authorizeNativeTransfer(expired, send);
  await jest.advanceTimersByTimeAsync(1_000);
  await expect(status).resolves.toBe(401);
  expect(send).not.toHaveBeenCalled();
  expect(server.signedOut).toBe(1);
});

it("still sends a token in its last seconds when the refresh was refused: the server takes it", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  const lastSeconds = jwt(Date.now() / 1000 + 10, 0);
  server.valid.add(lastSeconds);
  await expect(Promise.all([
    ...["/a", "/b", "/c"].map((path) => request(path, lastSeconds)),
    jest.advanceTimersByTimeAsync(1_000),
  ])).resolves.toBeDefined();
  const sent = (globalThis.fetch as jest.Mock).mock.calls.map(([url]) => String(url).replace("http://test.local", ""));
  expect(sent.filter((path) => ["/a", "/b", "/c"].includes(path))).toHaveLength(3);
  expect(server.signedOut).toBe(0);
});

// An account delete whose reply was lost, retried after the token expired: the refresh is refused
// (the account is gone), and only the delete's own answer, `account_deleted` for an expired token,
// says it was done. A write is sent.
it("still sends a write waiting on a refused refresh, so its own answer reaches the caller", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  const deleted = JSON.stringify({ detail: { code: "account_deleted", message: "gone" } });
  const served = globalThis.fetch;
  globalThis.fetch = jest.fn(async (url: RequestInfo | URL, init?: RequestInit) => (
    String(url).endsWith("/auth/me") ? new Response(deleted, { status: 401 }) : served(url, init)
  )) as typeof fetch;
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const answer = requestRaw("/auth/me", expired, { method: "DELETE" });
  await jest.advanceTimersByTimeAsync(1_000);
  const response = await answer;
  expect(response.status).toBe(401);
  expect(await response.text()).toBe(deleted);
});
