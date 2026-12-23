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
  /** The body of a request's 401 (the server's reason). */
  refusal?: string;
  /** A status every request (not a refresh) is answered with, in place of the token check. */
  status?: number;
  /** A public path, answered 200 whatever the token (a shared chat's page). */
  open?: string;
  /** A path answered 304 whatever the token (a profile the phone holds, unchanged). */
  unchanged?: string;
  /** A refresh issues a token the phone's clock already reads as expired (the clock is ahead). */
  issuesExpired?: boolean;
  /** The account a refresh answers with, as the real one sends the /auth/me body. */
  user?: { id: string; name: string };
  /** The reasons the session ended with, one per end. */
  reasons: (string | undefined)[];
};

/** A server that answers each request after `latency(n)` ms and a refresh after 80 ms. */
function serve(latency: (n: number) => number): Server {
  const server: Server = { refreshes: 0, signedOut: 0, valid: new Set(), revoked: false, reasons: [] };
  let n = 0;
  setUnauthorizedHandler((reason) => {
    server.signedOut += 1;
    server.reasons.push(reason);
  });
  globalThis.fetch = jest.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    if (String(url).endsWith("/auth/refresh")) {
      server.refreshes += 1;
      await wait(80);
      if (server.revoked) return new Response("", { status: 401 });
      const token = jwt(Date.now() / 1000 + (server.issuesExpired ? -60 : 3600), server.refreshes);
      server.valid.add(token);
      return new Response(JSON.stringify({
        access_token: token, refresh_token: `r${server.refreshes}`, ...(server.user ? { user: server.user } : {}),
      }));
    }
    const token = (init?.headers as Record<string, string>).Authorization?.slice("Bearer ".length) ?? "";
    // As fetch does, a request whose signal aborts rejects at once.
    await new Promise<void>((resolve, reject) => {
      const timer = setTimeout(resolve, latency(n++));
      init?.signal?.addEventListener("abort", () => {
        clearTimeout(timer);
        reject(Object.assign(new Error("Aborted"), { name: "AbortError" }));
      }, { once: true });
    });
    if (server.open && String(url).endsWith(server.open)) return new Response("{}");
    if (server.unchanged && String(url).endsWith(server.unchanged)) return new Response(null, { status: 304 });
    if (server.status) return new Response("", { status: server.status });
    return new Response(server.valid.has(token) ? "{}" : server.refusal ?? "", { status: server.valid.has(token) ? 200 : 401 });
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

// What the handler noted as the refresh began comes back with its result (review of #3197).
it("hands the refresh handler back what it noted as the refresh began", async () => {
  serve(() => 20);
  // The profile's revision moves while /auth/refresh is out (a Settings save): the note must be
  // the value from before the request, not one read with the answer (review of #3197).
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

// Twenty screens' requests wait on one refresh the server refuses: each used to go out anyway
// with the expired token, for twenty 401s (auth review, 2026-12-21). One goes out, to carry the
// server's reason; the session ends once.
it("sends one request waiting on a refused refresh once its token has expired, and ends the session once", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const results = Array.from({ length: 20 }, (_, n) => request(`/r${n}`, expired).catch((error: unknown) => error));
  await jest.advanceTimersByTimeAsync(1_000);
  const errors = await Promise.all(results);
  expect(server.refreshes).toBe(1);
  const sent = (globalThis.fetch as jest.Mock).mock.calls.filter(([url]) => !String(url).endsWith("/auth/refresh"));
  expect(sent).toHaveLength(1);
  expect(errors.every((error) => error instanceof ApiRequestError && error.status === 401)).toBe(true);
  expect(server.signedOut).toBe(1);
});

// An account deleted from another phone, opened here past its token's hour: the refresh is
// refused with no reason, and only a request's own 401 says the account is gone (review of
// #3197). The one request sent carries it, so the deleted account's drafts go.
it("ends the session with the reason the one request sent was told", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  server.refusal = '{"detail":{"code":"account_deleted","message":"gone"}}';
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const results = Array.from({ length: 5 }, (_, n) => request(`/r${n}`, expired).catch((error: unknown) => error));
  await jest.advanceTimersByTimeAsync(1_000);
  await Promise.all(results);
  expect(server.reasons).toEqual(["account_deleted"]);
});

// Delete account reached the server but its answer was lost; Delete again after the token
// expired: the server refuses the refresh (the account is gone), and only the DELETE itself is
// told `account_deleted`. A write the user asked for is still sent (review of #3197).
// With a read already asking: the write is still sent, a second read is not (review of #3197).
it("still sends a write waiting on a refused refresh, so its own answer reaches the caller", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const done = [
    request("/r0", expired),
    request("/r1", expired),
    request("/w", expired, { method: "DELETE" }),
  ].map((call) => call.catch((error: unknown) => error));
  await jest.advanceTimersByTimeAsync(1_000);
  await Promise.all(done);
  const sent = (globalThis.fetch as jest.Mock).mock.calls.map(([url]) => String(url).replace("http://test.local", ""));
  expect(sent.filter((path) => path === "/w")).toHaveLength(1);
  expect(sent.filter((path) => path === "/r1")).toHaveLength(0);
});

// A transfer waiting while the one read asks the server: ending the session itself, as
// "rejected", would drop the asking read's account_deleted (review of #3197).
it("leaves ending the session to the asking read when a transfer waits on the same refusal", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  server.refusal = '{"detail":{"code":"account_deleted","message":"gone"}}';
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const asking = request("/r0", expired).catch((error: unknown) => error);
  const send = jest.fn(async () => 200);
  const status = authorizeNativeTransfer(expired, send);
  await jest.advanceTimersByTimeAsync(1_000);
  await asking;
  await expect(status).resolves.toBe(401);
  expect(send).not.toHaveBeenCalled();
  expect(server.reasons).toEqual(["account_deleted"]);
  expect(server.signedOut).toBe(1);
});

// The asking read's token was replaced by an earlier refresh: its retry with the newer token
// asks in its place, so the session still ends (review of #3197).
it("ends the session when the asking read retries with a token an earlier refresh issued", async () => {
  const server = serve(() => 20);
  const expired = jwt(Date.now() / 1000 - 10, 0);
  // An earlier refresh issued a newer token; a screen still holds the old one, and both expire.
  const first = request("/r-first", expired);
  await jest.advanceTimersByTimeAsync(1_000);
  await first;
  expect(server.refreshes).toBe(1);
  await jest.advanceTimersByTimeAsync(2 * 3600_000);
  server.revoked = true;
  server.valid.clear();
  server.refusal = '{"detail":{"code":"account_deleted","message":"gone"}}';
  const done = request("/r0", expired).catch((error: unknown) => error);
  await jest.advanceTimersByTimeAsync(1_000);
  await done;
  expect(server.reasons).toEqual(["account_deleted"]);
});

// The asking read's screen was left while held reads had already failed: another read asks, so
// the session still ends, with the server's reason (review of #3197).
it("asks again when the asking read's caller lets go of it", async () => {
  const server = serve(() => 200);
  server.revoked = true;
  server.refusal = '{"detail":{"code":"account_deleted","message":"gone"}}';
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const leave = new AbortController();
  const asking = request("/r0", expired, { signal: leave.signal }).catch((error: unknown) => error);
  const held = request("/r1", expired).catch((error: unknown) => error);
  await jest.advanceTimersByTimeAsync(150);
  leave.abort();
  await jest.advanceTimersByTimeAsync(1_000);
  await Promise.all([asking, held]);
  const sent = (globalThis.fetch as jest.Mock).mock.calls.map(([url]) => String(url).replace("http://test.local", ""));
  expect(sent).toEqual(["/auth/refresh", "/r0", "/auth/me"]);
  expect(server.reasons).toEqual(["account_deleted"]);
});

// A screen left while a refused read's reason was read: the cut-off body says nothing, and the
// account read asks in its place, so a deleted account still ends as deleted (review of #3197).
it("asks the account read when a screen leaves while a 401's reason is read", async () => {
  const server = serve(() => 50);
  server.revoked = true;
  server.refusal = '{"detail":{"code":"account_deleted","message":"gone"}}';
  const served = globalThis.fetch;
  globalThis.fetch = jest.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    if (!String(url).endsWith("/r0")) return served(url, init);
    const signal = init?.signal as AbortSignal;
    // A body still arriving, which the request's cancel cuts off.
    const body = () => new Promise<string>((_resolve, reject) => {
      signal.addEventListener("abort", () => reject(Object.assign(new Error("Aborted"), { name: "AbortError" })), { once: true });
    });
    return { status: 401, ok: false, headers: new Headers(), text: body, clone: () => ({ text: body }) } as unknown as Response;
  }) as typeof fetch;
  const leave = new AbortController();
  const read = request("/r0", jwt(Date.now() / 1000 + 3600, 0), { signal: leave.signal }).catch((error: unknown) => error);
  await jest.advanceTimersByTimeAsync(150);
  leave.abort();
  await jest.advanceTimersByTimeAsync(1_000);
  await read;
  const sent = (globalThis.fetch as jest.Mock).mock.calls.map(([url]) => String(url).replace("http://test.local", ""));
  expect(sent).toEqual(["/r0", "/auth/refresh", "/auth/me"]);
  expect(server.reasons).toEqual(["account_deleted"]);
});

// The question went to the account read, whose own 401 body then stalled until its deadline: no
// reason was read, it could hand the question to no one, and the session stayed (review of #3197).
// It ends, with no reason.
it("ends the session when the account read's own refusal cannot be read", async () => {
  const server = serve(() => 50);
  server.revoked = true;
  const served = globalThis.fetch;
  globalThis.fetch = jest.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    if (!String(url).endsWith("/r0") && !String(url).endsWith("/auth/me")) return served(url, init);
    const signal = init?.signal as AbortSignal;
    // A body still arriving, which the request's cancel or deadline cuts off.
    const body = () => new Promise<string>((_resolve, reject) => {
      signal.addEventListener("abort", () => reject(Object.assign(new Error("Aborted"), { name: "AbortError" })), { once: true });
    });
    return { status: 401, ok: false, headers: new Headers(), text: body, clone: () => ({ text: body }) } as unknown as Response;
  }) as typeof fetch;
  const leave = new AbortController();
  const read = request("/r0", jwt(Date.now() / 1000 + 3600, 0), { signal: leave.signal }).catch((error: unknown) => error);
  await jest.advanceTimersByTimeAsync(150);
  leave.abort();
  await jest.advanceTimersByTimeAsync(31_000);
  await read;
  const sent = (globalThis.fetch as jest.Mock).mock.calls.map(([url]) => String(url).replace("http://test.local", ""));
  expect(sent).toEqual(["/r0", "/auth/refresh", "/auth/me"]);
  expect(server.signedOut).toBe(1);
  expect(server.reasons).toStrictEqual([undefined]);
});

// The server failed the asking read: the refused refresh already settled it, and the session
// ends once, keeping drafts (no reason).
it("ends the session with no reason when the asking read gets no answer", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  server.status = 503;
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const results = Array.from({ length: 3 }, (_, n) => request(`/r${n}`, expired).catch((error: unknown) => error));
  await jest.advanceTimersByTimeAsync(1_000);
  await Promise.all(results);
  expect(server.signedOut).toBe(1);
  expect(server.reasons).toStrictEqual([undefined]);
});

// A hung API: the asking read's own deadline aborts the signal it was given, which is no caller
// letting go. The session ends then, with no reason, not after a second read's deadline too.
it("ends the session, asking nothing more, when the asking read's deadline runs out", async () => {
  const server = serve(() => 10 * 60_000);
  server.revoked = true;
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const done = request("/r0", expired).catch((error: unknown) => error);
  await jest.advanceTimersByTimeAsync(35_000);
  await done;
  const sent = (globalThis.fetch as jest.Mock).mock.calls.map(([url]) => String(url).replace("http://test.local", ""));
  expect(sent).toEqual(["/auth/refresh", "/r0"]);
  expect(server.signedOut).toBe(1);
  expect(server.reasons).toStrictEqual([undefined]);
});

// The account was deleted on another phone while this one's token is still good by the clock:
// a download is the first to be refused, and cannot read why. A read asks (review of #3197).
it("asks why through a read when a transfer is refused and its refresh too", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  server.refusal = '{"detail":{"code":"account_deleted","message":"gone"}}';
  const good = jwt(Date.now() / 1000 + 600, 0);
  const status = authorizeNativeTransfer(good, jest.fn(async () => 401));
  await jest.advanceTimersByTimeAsync(1_000);
  await expect(status).resolves.toBe(401);
  expect(server.reasons).toEqual(["account_deleted"]);
  expect(server.signedOut).toBe(1);
});

// The refresh succeeded and the server refused the new token too: nothing is left to ask, and
// a read asking would only refresh once more (review of #3197).
it("ends the session at once when a transfer is refused after a refresh that succeeded", async () => {
  const server = serve(() => 20);
  const good = jwt(Date.now() / 1000 + 600, 0);
  const status = authorizeNativeTransfer(good, jest.fn(async () => 401));
  await jest.advanceTimersByTimeAsync(1_000);
  await expect(status).resolves.toBe(401);
  const sent = (globalThis.fetch as jest.Mock).mock.calls.map(([url]) => String(url).replace("http://test.local", ""));
  expect(sent).toEqual(["/auth/refresh"]);
  expect(server.signedOut).toBe(1);
});

// A token still good by the clock: the read asking for the transfer is an ordinary one, and its
// failure ends the session as the transfer's own 401 did (review of #3197).
it.each([
  ["a 5xx", 503, 1_000],
  ["a flood limit", 429, 1_000],
  ["its deadline", undefined, 40_000],
])("ends the session when the read asking for a refused transfer gets %s", async (_name, status, after) => {
  const server = serve(() => (status ? 20 : 10 * 60_000));
  server.revoked = true;
  server.status = status;
  const good = jwt(Date.now() / 1000 + 600, 0);
  const transfer = authorizeNativeTransfer(good, jest.fn(async () => 401));
  await jest.advanceTimersByTimeAsync(after);
  await expect(transfer).resolves.toBe(401);
  expect(server.signedOut).toBe(1);
  expect(server.reasons).toStrictEqual([undefined]);
});

// The phone's clock is ahead, so the token it holds looks expired and is sent as it is. The
// account read that asks for a refused transfer must still settle a 5xx (review of #3197).
it("ends the session when the account read for a refused transfer gets a 5xx under a doubted clock", async () => {
  const server = serve(() => 20);
  server.issuesExpired = true;
  const held = request("/a", jwt(Date.now() / 1000 - 10, 0));
  await jest.advanceTimersByTimeAsync(1_000);
  await held;
  expect(server.refreshes).toBe(1);
  const doubted = [...server.valid][0]!;
  server.revoked = true;
  server.status = 503;
  const transfer = authorizeNativeTransfer(doubted, jest.fn(async () => 401));
  await jest.advanceTimersByTimeAsync(1_000);
  await expect(transfer).resolves.toBe(401);
  expect(server.signedOut).toBe(1);
  expect(server.reasons).toStrictEqual([undefined]);
});

// An expired token's asking read settles its own no-answer: the session ends once, not twice.
it("ends the session once when the read asking for an expired transfer gets a 5xx", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  server.status = 503;
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const transfer = authorizeNativeTransfer(expired, jest.fn(async () => 401));
  await jest.advanceTimersByTimeAsync(1_000);
  await expect(transfer).resolves.toBe(401);
  expect(server.signedOut).toBe(1);
});

// The server takes a token the phone's clock calls expired: the account read asking why the
// refresh was refused is answered, so the session holds, as when it asks for a transfer
// (review of #3197).
it("keeps the session when the account read asking why a refresh was refused is answered", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  server.open = "/auth/me";
  const read = request("/auth/me", jwt(Date.now() / 1000 - 10, 0));
  await jest.advanceTimersByTimeAsync(1_000);
  await expect(read).resolves.toBeDefined();
  expect(server.signedOut).toBe(0);
});

// The profile the phone holds is unchanged (304, its ETag sent): answered, as a 200 is.
it("keeps the session when the account read asking why a refresh was refused is answered unchanged", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  server.unchanged = "/auth/me";
  const read = requestRaw("/auth/me", jwt(Date.now() / 1000 - 10, 0), { headers: { "If-None-Match": "\"v1\"" } });
  await jest.advanceTimersByTimeAsync(1_000);
  await expect(read).resolves.toHaveProperty("status", 304);
  expect(server.signedOut).toBe(0);
});

// The asking read was answered, but by a page anyone may read: it cannot say why, so the account
// read asks, and its 401 ends the session with the reason (review of #3197).
it("asks through the account read when the asking read is answered by a public page", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  server.open = "/shares/s1";
  server.refusal = '{"detail":{"code":"account_deleted","message":"gone"}}';
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const page = request("/shares/s1", expired);
  await jest.advanceTimersByTimeAsync(1_000);
  await page;
  const sent = (globalThis.fetch as jest.Mock).mock.calls.map(([url]) => String(url).replace("http://test.local", ""));
  expect(sent).toEqual(["/auth/refresh", "/shares/s1", "/auth/me"]);
  expect(server.reasons).toStrictEqual(["account_deleted"]);
});

// A flood limit answers the asking read and the account read alike: asked once, the session ends.
it("ends the session once, asking no further, when a flood limit answers the account read too", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  server.status = 429;
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const done = request("/r0", expired).catch((error: unknown) => error);
  await jest.advanceTimersByTimeAsync(1_000);
  await done;
  const sent = (globalThis.fetch as jest.Mock).mock.calls.map(([url]) => String(url).replace("http://test.local", ""));
  expect(sent).toEqual(["/auth/refresh", "/r0", "/auth/me"]);
  expect(server.signedOut).toBe(1);
  expect(server.reasons).toStrictEqual([undefined]);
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
  // Three at once: none is held for a read asking (review of #3197).
  await expect(Promise.all([
    ...["/a", "/b", "/c"].map((path) => request(path, lastSeconds)),
    jest.advanceTimersByTimeAsync(1_000),
  ])).resolves.toBeDefined();
  const sent = (globalThis.fetch as jest.Mock).mock.calls.map(([url]) => String(url).replace("http://test.local", ""));
  expect(sent.filter((path) => ["/a", "/b", "/c"].includes(path))).toHaveLength(3);
  expect(server.signedOut).toBe(0);
});

it("answers a launch with the account the refresh returned, for the token it issued only", async () => {
  const server = serve(() => 20);
  server.user = { id: "account-a", name: "Alice" };
  const expired = jwt(Date.now() / 1000 - 10, 0);
  const pending = freshAccessToken(expired);
  await jest.advanceTimersByTimeAsync(200);
  const fresh = await pending;
  expect(fresh).not.toBe(expired);
  expect(refreshedAccount(fresh)).toEqual({ id: "account-a", name: "Alice" });
  expect(refreshedAccount(expired)).toBeNull();
});

it("ends the session once if the final account lookup returns 401 but its body stalls", async () => {
  const server = serve(() => 20);
  server.revoked = true;
  const served = globalThis.fetch;
  globalThis.fetch = jest.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    if (!String(url).endsWith("/auth/me")) return served(url, init);
    const signal = init?.signal as AbortSignal;
    // A body still arriving, which the request's cancel cuts off.
    const body = () => new Promise<string>((_resolve, reject) => {
      signal.addEventListener("abort", () => reject(Object.assign(new Error("Aborted"), { name: "AbortError" })), { once: true });
    });
    return { status: 401, ok: false, headers: new Headers(), text: body, clone: () => ({ text: body }) } as unknown as Response;
  }) as typeof fetch;
  const transfer = authorizeNativeTransfer(jwt(Date.now() / 1000 + 600, 0), jest.fn(async () => 401));
  await jest.advanceTimersByTimeAsync(40_000);
  await expect(transfer).resolves.toBe(401);
  expect(server.reasons).toEqual([undefined]);
  expect((globalThis.fetch as jest.Mock).mock.calls.filter(([url]) => String(url).endsWith("/auth/me"))).toHaveLength(1);
});
