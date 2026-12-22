/**
 * A 401's body is read for its reason before the session ends. A read the request's own cancel
 * cut off is no failure: Sentry hears only of a body that broke by itself (review of #3197).
 */
import { request, setUnauthorizedHandler } from "@/lib/api/client";

jest.mock("@/lib/config", () => ({ getApiUrl: () => "http://test.local" }));
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: () => 1,
  requireTokenSession: () => {},
  SessionChangedError: class extends Error {},
  getRefreshToken: async () => "r0",
  setTokenPair: async () => true,
}));
const mockReport = jest.fn();
jest.mock("@/lib/sentry", () => ({ reportFailure: (...args: unknown[]) => mockReport(...args) }));

const token = `h.${btoa(JSON.stringify({ exp: Date.now() / 1000 + 3600 }))}.s`;

/** Every request refused 401, its body's read failing; `during` runs as the read starts. */
function refuseWithUnreadableBody(during: () => void) {
  globalThis.fetch = jest.fn(async () => {
    const response = new Response("", { status: 401 });
    response.clone = () =>
      ({
        text: async () => {
          during();
          throw new Error("fetch failed: Fetch request has been canceled");
        },
      }) as unknown as Response;
    return response;
  }) as typeof fetch;
}

beforeEach(() => {
  mockReport.mockReset();
  setUnauthorizedHandler(() => {});
});

it("reports nothing for a refusal's body the caller's cancel cut off", async () => {
  const caller = new AbortController();
  refuseWithUnreadableBody(() => caller.abort());
  await request("/a", token, { signal: caller.signal }).catch(() => null);
  expect(mockReport).not.toHaveBeenCalledWith("refusal_body_unreadable", expect.anything());
});

it("reports a refusal's body that could not be read by itself", async () => {
  refuseWithUnreadableBody(() => {});
  await request("/a", token).catch(() => null);
  expect(mockReport).toHaveBeenCalledWith("refusal_body_unreadable", expect.any(Error));
});
