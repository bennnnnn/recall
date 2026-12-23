import { chatWebSocketUrl, checkHealth } from "@/lib/api/connectivity";

jest.mock("@/lib/config", () => ({
  getApiUrl: () => "http://test.local",
}));

jest.mock("@/lib/auth/session", () => ({
  getRefreshToken: jest.fn(),
  setTokenPair: jest.fn(),
}));

const mockFetch = jest.fn();
globalThis.fetch = mockFetch as unknown as typeof fetch;

beforeEach(() => {
  mockFetch.mockReset();
});

describe("api connectivity", () => {
  it("chatWebSocketUrl converts http base to ws", () => {
    expect(chatWebSocketUrl("abc-123")).toBe("ws://test.local/ws/chats/abc-123");
  });

  it("checkHealth returns true when the API and its dependencies answer", async () => {
    mockFetch.mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ status: "ok" }) });
    await expect(checkHealth()).resolves.toBe(true);
    // Not liveness (/health answers 200 with the database down), and an AbortSignal.
    expect(mockFetch).toHaveBeenCalledWith(
      "http://test.local/health/dependencies",
      expect.objectContaining({
        signal: expect.any(AbortSignal),
        headers: { "X-Request-ID": expect.stringMatching(/^[A-Za-z0-9_-]{1,64}$/) },
      }),
    );
  });

  // Each answer is a 200 that says ok (a portal's page or redirect does), so only its own
  // rule turns it away.
  const html = { get: (name: string) => (name === "content-type" ? "text/html; charset=utf-8" : null) };
  it.each([
    ["a redirect", { redirected: true, json: async () => ({ status: "ok" }) }],
    ["another URL", { url: "http://portal.test/login", json: async () => ({ status: "ok" }) }],
    ["an HTML page", { headers: html, json: async () => ({ status: "ok" }) }],
    ["a degraded API", { json: async () => ({ status: "degraded" }) }],
  ])("requires Raylem health JSON: %s is not online", async (_name, response) => {
    mockFetch.mockResolvedValueOnce({ ok: true, status: 200, ...response });
    await expect(checkHealth()).resolves.toBe(false);
  });

  it.each([
    ["a refused /health", { ok: false, status: 503, json: async () => ({ status: "ok" }) }],
    ["an HTML /health", { ok: true, status: 200, headers: html, json: async () => ({ status: "ok" }) }],
    ["a redirected /health", { ok: true, status: 200, redirected: true, json: async () => ({ status: "ok" }) }],
  ])("a 404 alone is not online: %s after it", async (_name, health) => {
    mockFetch.mockResolvedValueOnce({ ok: false, status: 404 });
    mockFetch.mockResolvedValueOnce(health);
    await expect(checkHealth()).resolves.toBe(false);
  });

  // The native stack reports its own address normalised: lower-case host, default port dropped.
  it("takes the API's own address, normalised, for no redirect", async () => {
    mockFetch.mockResolvedValueOnce({
      ok: true, status: 200, url: "http://TEST.local:80/health/dependencies", json: async () => ({ status: "ok" }),
    });
    await expect(checkHealth()).resolves.toBe(true);
  });

  it("aborts a stalled health body when its own deadline expires", async () => {
    jest.useFakeTimers();
    try {
      const json = jest.fn(() => new Promise(() => undefined));
      mockFetch.mockResolvedValueOnce({ status: 200, json });
      const result = checkHealth(100);
      await jest.advanceTimersByTimeAsync(99);
      const signal = mockFetch.mock.calls[0][1].signal as AbortSignal;
      expect(json).toHaveBeenCalled();
      expect(signal.aborted).toBe(false);
      await jest.advanceTimersByTimeAsync(1);
      expect(signal.aborted).toBe(true);
      await expect(result).resolves.toBe(false);
    } finally {
      jest.useRealTimers();
    }
  });

  it("checkHealth returns false on network error", async () => {
    mockFetch.mockRejectedValueOnce(new Error("offline"));
    await expect(checkHealth()).resolves.toBe(false);
  });

  it("checkHealth returns false when response is not ok", async () => {
    mockFetch.mockResolvedValueOnce({ ok: false, status: 503 });
    await expect(checkHealth()).resolves.toBe(false);
  });

  it("checkHealth returns true from an API that predates the dependency check (404)", async () => {
    // A rollback, or an app update out before the API's: the server is up, as /health said.
    mockFetch.mockResolvedValueOnce({ ok: false, status: 404 });
    mockFetch.mockResolvedValueOnce({ status: 200, json: async () => ({ status: "ok" }) });
    await expect(checkHealth()).resolves.toBe(true);
  });
});
