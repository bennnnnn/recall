import { loginWithApple, loginWithDev, loginWithEmail, loginWithGoogle, startEmailSignIn } from "@/features/auth/api";
import { AccountExistsError, accountExistsProvider } from "@/features/auth/model/accountExists";
import { SignInRefusedError, signInRefusalKey } from "@/features/auth/model/signInRefusal";
import { ApiRequestError, fetchWithTimeout } from "@/lib/api/client";
import { ensureLocale } from "@/lib/i18n";

jest.mock("@/lib/config", () => ({ getApiUrl: () => "https://api.test" }));
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: () => 0,
  requireTokenSession: jest.fn(),
  SessionChangedError: class extends Error {},
  getRefreshToken: jest.fn(),
  setTokenPair: jest.fn(),
}));
jest.mock("@/lib/api/client", () => ({
  ...jest.requireActual("@/lib/api/client"),
  apiUrl: (path: string) => `https://api.test${path}`,
  fetchWithTimeout: jest.fn(),
}));
jest.mock("@/lib/auth/deviceSession", () => ({ deviceSessionFields: () => ({}) }));

const ACCOUNT_EXISTS = JSON.stringify({
  detail: {
    code: "account_exists",
    sign_in_with: "apple",
    message: "This email already has a Raylem account.",
  },
});

function refusal(status: number, code: string, message: string): Response {
  return reply(status, JSON.stringify({ detail: { code, message } }));
}

function reply(status: number, body: string): Response {
  return { ok: status < 400, status, text: async () => body, json: async () => JSON.parse(body) } as unknown as Response;
}

describe("accountExistsProvider", () => {
  it.each([
    [409, ACCOUNT_EXISTS, "apple"],
    [409, ACCOUNT_EXISTS.replace('"apple"', '"google"'), "google"],
    [409, ACCOUNT_EXISTS.replace('"apple"', '"dev"'), null],
    [409, JSON.stringify({ detail: "This email is taken" }), null],
    [409, JSON.stringify({ detail: { code: "other", sign_in_with: "apple" } }), null],
    [409, "not json", null],
    [401, ACCOUNT_EXISTS, null],
  ])("status %s body %s → %s", (status, body, expected) => {
    expect(accountExistsProvider(new ApiRequestError(status, body))).toBe(expected);
  });
});

describe("login errors", () => {
  it.each([
    ["Google", () => loginWithGoogle("id-token")],
    ["Apple", () => loginWithApple("id-token", null, "nonce")],
  ])("%s sign-in turns the 409 into AccountExistsError", async (_name, login) => {
    jest.mocked(fetchWithTimeout).mockResolvedValueOnce(reply(409, ACCOUNT_EXISTS));
    const error = await login().catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(AccountExistsError);
    expect((error as AccountExistsError).signInWith).toBe("apple");
  });

  // A gateway in front of the API answered: no answer from Raylem, as the chat counts it.
  it.each([502, 503, 504])("turns a gateway's codeless %s into no answer", async (status) => {
    jest.mocked(fetchWithTimeout).mockResolvedValueOnce(reply(status, "<html>Bad gateway</html>"));
    const error = await loginWithGoogle("id-token").catch((caught: unknown) => caught);
    expect(error).toEqual(new SignInRefusedError("common.unreachable"));
  });

  it.each([
    ["Google", () => loginWithGoogle("id-token"), refusal(401, "google_token_invalid", "Invalid Google ID token"), "login.error_generic"],
    ["Google", () => loginWithGoogle("id-token"), refusal(503, "google_unavailable", "Google sign-in is unavailable right now"), "login.error_unavailable"],
    ["Apple", () => loginWithApple("id-token", null, "nonce"), refusal(401, "apple_email_unverified", "Apple email address is not verified"), "login.error_apple_email_unverified"],
    ["Apple", () => loginWithApple("id-token", null, "nonce"), refusal(429, "sign_in_rate_limited", "Too many login attempts. Try again shortly."), "common.rate_limited"],
    ["dev", () => loginWithDev(), refusal(403, "dev_auth_disabled", "Dev auth disabled"), "login.error_dev_disabled"],
    ["dev", () => loginWithDev(), refusal(503, "sign_in_unavailable", "Sign-in is unavailable right now. Try again in a moment."), "login.error_unavailable"],
    // Dev login passes the request limiter: with Redis down it answers the API's own outage body.
    ["dev", () => loginWithDev(), refusal(503, "unavailable", "Service temporarily unavailable. Please retry shortly."), "login.error_unavailable"],
    ["email", () => loginWithEmail("a@b.co", { password: "pw" }), refusal(401, "email_sign_in_failed", "Wrong email or password"), "login.error_email_credentials"],
    // The store-review account unset: a bare 404, worded as any failed sign-in.
    ["email", () => loginWithEmail("a@b.co", { password: "pw" }), reply(404, JSON.stringify({ detail: { code: "not_found", message: "Not Found" } })), "login.error_generic"],
    ["email code", () => loginWithEmail("a@b.co", { code: "123456" }), refusal(401, "email_code_wrong", "That code isn't right"), "login.error_code_wrong"],
    ["email code", () => loginWithEmail("a@b.co", { code: "123456" }), refusal(401, "email_code_expired", "That code has expired"), "login.error_code_expired"],
  ] as const)("%s sign-in names the refusal's line, not the server's English (%#)", async (_name, login, answer, key) => {
    // The login screen showed the server's English as it came, in every language.
    jest.mocked(fetchWithTimeout).mockResolvedValueOnce(answer);
    const error = await login().catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(SignInRefusedError);
    expect((error as SignInRefusedError).key).toBe(key);
  });
});

describe("loginWithEmail", () => {
  it("posts the email and password to /auth/email with the sign-in page's agreement", async () => {
    const account = { access_token: "a", refresh_token: "r", user: { id: "u" } };
    jest.mocked(fetchWithTimeout).mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => account,
    } as unknown as Response);
    await expect(loginWithEmail("reviewer@raylem.app", { password: "secret pass" })).resolves.toEqual(account);
    const [url, init] = jest.mocked(fetchWithTimeout).mock.calls.at(-1)!;
    expect(url).toBe("https://api.test/auth/email");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toMatchObject({
      email: "reviewer@raylem.app",
      password: "secret pass",
      ai_data_consent: true,
    });
  });
});

describe("loginWithEmail with a code", () => {
  it("posts the email and the code to /auth/email/code with the sign-in page's agreement", async () => {
    const account = { access_token: "a", refresh_token: "r", user: { id: "u" } };
    jest.mocked(fetchWithTimeout).mockResolvedValueOnce(reply(200, JSON.stringify(account)));
    await expect(loginWithEmail("maya@example.com", { code: "042817" })).resolves.toEqual(account);
    const [url, init] = jest.mocked(fetchWithTimeout).mock.calls.at(-1)!;
    expect(url).toBe("https://api.test/auth/email/code");
    const body = JSON.parse(String(init?.body));
    expect(body).toMatchObject({ email: "maya@example.com", code: "042817", ai_data_consent: true });
    expect(body).not.toHaveProperty("password");
  });
});

describe("signInRefusalKey", () => {
  const refused = (status: number, detail: unknown) =>
    new ApiRequestError(status, JSON.stringify({ detail }));

  it.each([
    // A code this phone does not know yet: the one generic line, whatever the status.
    [503, { code: "sign_in_paused", message: "Paused" }, "login.error_generic"],
    [401, { code: "google_token_expired", message: "Expired" }, "login.error_generic"],
    // No code: something in front of the API (a gateway's 503, the request limiter's 429).
    [503, "Service temporarily unavailable. Please retry shortly.", "login.error_unavailable"],
    [429, "Too many requests. Please slow down.", "common.rate_limited"],
    [401, "Invalid Google ID token", "login.error_generic"],
    [404, "Not Found", "login.error_generic"],
    [422, [{ msg: "Field required" }], "login.error_generic"],
  ])("status %s %j → %s", (status, detail, key) => {
    expect(signInRefusalKey(refused(status, detail))).toBe(key);
  });

  it("reads a body that is not JSON by its status", () => {
    expect(signInRefusalKey(new ApiRequestError(503, "<html>Bad gateway</html>"))).toBe("login.error_unavailable");
    expect(signInRefusalKey(new ApiRequestError(500, "Internal Server Error"))).toBe("login.error_generic");
  });
});

describe("sign-in deadline (NET-17)", () => {
  afterEach(() => jest.useRealTimers());

  it.each(["late", "headers", "body"])("bounds email start at 25 seconds through the real fetch helper (%s)", async (stage) => {
    jest.useFakeTimers();
    const client = jest.requireActual<typeof import("@/lib/api/client")>("@/lib/api/client");
    jest.mocked(fetchWithTimeout).mockImplementationOnce(client.fetchWithTimeout);
    const send = jest.spyOn(globalThis, "fetch").mockImplementationOnce((_url, init) =>
      new Promise<Response>((resolve, reject) => {
        init?.signal?.addEventListener("abort", () => reject(new Error("cancelled")));
        if (stage === "late") setTimeout(() => resolve(reply(200, '{"next":"code","sent":true}')), 16_000);
        if (stage === "body") resolve({ ok: true, json: () => new Promise(() => {}) } as unknown as Response);
      }));
    try {
      const settled = jest.fn();
      const result = startEmailSignIn("maya@example.com").catch((error: unknown) => error);
      void result.then(settled);
      await jest.advanceTimersByTimeAsync(15_001);
      expect(settled).not.toHaveBeenCalled();
      expect(send.mock.calls.at(-1)?.[1]?.signal?.aborted).toBe(false);
      await jest.advanceTimersByTimeAsync(9998);
      if (stage === "late") {
        await expect(result).resolves.toEqual({ next: "code", sent: true });
      } else {
        expect(settled).not.toHaveBeenCalled();
        await jest.advanceTimersByTimeAsync(1);
        await expect(result).resolves.toEqual(new SignInRefusedError("common.unreachable"));
        if (stage === "headers") expect(send.mock.calls.at(-1)?.[1]?.signal?.aborted).toBe(true);
      }
    } finally {
      send.mockRestore();
    }
  });

  it("gives up when the reply's body never finishes", async () => {
    jest.useFakeTimers();
    jest.mocked(fetchWithTimeout).mockResolvedValueOnce(
      { ok: true, status: 200, json: () => new Promise(() => undefined) } as unknown as Response,
    );
    const outcome = loginWithGoogle("id-token").catch((caught: unknown) => caught);
    await jest.advanceTimersByTimeAsync(15_000);
    await expect(outcome).resolves.toEqual(new SignInRefusedError("common.unreachable"));
  });
});

describe("a sign-in that gets no answer", () => {
  it.each([
    ["Google", () => loginWithGoogle("id-token")],
    ["Apple", () => loginWithApple("id-token", null, "nonce")],
    ["dev", () => loginWithDev()],
  ])("%s names the unreachable line, not the English", async (_name, login) => {
    // "Could not reach the Raylem server…" or "Network request failed" was shown as it came.
    for (const failure of [new TypeError("Network request failed"), new Error("Could not reach the Raylem server.")]) {
      jest.mocked(fetchWithTimeout).mockRejectedValueOnce(failure);
      const error = await login().catch((caught: unknown) => caught);
      expect(error).toEqual(new SignInRefusedError("common.unreachable"));
    }
  });
});

describe("the agreement a sign-in carries", () => {
  // The sign-in page's line says continuing agrees; the server records it with the sign-in,
  // so a new account no longer stops on a separate consent screen.
  it.each([
    ["/auth/google", () => loginWithGoogle("id-token")],
    ["/auth/apple", () => loginWithApple("id-token", null, "nonce")],
    ["/auth/dev", () => loginWithDev()],
  ])("%s says the user agreed by tapping", async (path, login) => {
    jest.mocked(fetchWithTimeout).mockResolvedValueOnce(
      { ok: true, status: 200, json: async () => ({}) } as unknown as Response,
    );
    await login();
    const [url, init] = jest.mocked(fetchWithTimeout).mock.calls.at(-1) ?? [];
    expect(url).toBe(`https://api.test${path}`);
    expect(JSON.parse(String(init?.body))).toMatchObject({ ai_data_consent: true, locale: "en" });
  });

  it("sends the language the sign-in page is shown in, so a new account starts in it", async () => {
    await ensureLocale("fr");
    try {
      jest.mocked(fetchWithTimeout).mockResolvedValueOnce(
        { ok: true, status: 200, json: async () => ({}) } as unknown as Response,
      );
      await loginWithDev();
      const [, init] = jest.mocked(fetchWithTimeout).mock.calls.at(-1) ?? [];
      expect(JSON.parse(String(init?.body))).toMatchObject({ locale: "fr" });
    } finally {
      await ensureLocale("en");
    }
  });
});

describe("startEmailSignIn", () => {
  it.each([
    [{ next: "code", sent: true }, { next: "code", sent: true }],
    // The last code still works, and none was sent now.
    [{ next: "code", sent: false }, { next: "code", sent: false }],
    [{ next: "password", sent: false }, { next: "password", sent: false }],
    // An answer this phone does not know asks for the code: the server mailed one or the
    // no-account email.
    [{ next: "something new" }, { next: "code", sent: true }],
  ])("posts the email and the page's language, and reads %j", async (answer, next) => {
    jest.mocked(fetchWithTimeout).mockResolvedValueOnce(reply(200, JSON.stringify(answer)));
    await expect(startEmailSignIn("maya@example.com")).resolves.toEqual(next);
    const [url, init] = jest.mocked(fetchWithTimeout).mock.calls.at(-1)!;
    expect(url).toBe("https://api.test/auth/email/start");
    expect(JSON.parse(String(init?.body))).toEqual({ email: "maya@example.com", locale: "en" });
  });

  it.each([
    [refusal(429, "sign_in_rate_limited", "Too many login attempts. Try again shortly."), "common.rate_limited"],
    [refusal(503, "email_code_unsent", "The sign-in email could not be sent"), "login.error_code_unsent"],
    [refusal(422, "email_code_undeliverable", "This email address can't receive mail"), "login.error_email_undeliverable"],
  ] as const)("names the refusal's line (%#)", async (answer, key) => {
    jest.mocked(fetchWithTimeout).mockResolvedValueOnce(answer);
    const error = await startEmailSignIn("maya@example.com").catch((caught: unknown) => caught);
    expect(error).toEqual(new SignInRefusedError(key));
  });
});
