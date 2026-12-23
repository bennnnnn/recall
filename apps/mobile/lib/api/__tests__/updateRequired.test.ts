/**
 * A forced update: once the API stops serving this build (426 `update_required`), any call
 * to it hands the refusal here and the root layout shows only "Update Raylem" with the
 * store links the refusal carries (a build already on phones cannot learn them later).
 */
import fixture from "../../../../../docs/fixtures/error_codes.json";
import { ApiRequestError, fetchWithTimeout, request } from "@/lib/api/client";
import { reportFailure } from "@/lib/sentry";
import {
  noteUpdateRequired,
  readUpdateRequired,
  resetUpdateRequiredForTest,
  subscribeUpdateRequired,
  UPDATE_REQUIRED_CODE,
  updateRequiredLinks,
} from "@/lib/api/updateRequired";

jest.mock("@/lib/config", () => ({ getApiUrl: () => "http://test.local" }));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn(), noteApiFailure: jest.fn() }));
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: () => 0,
  requireTokenSession: () => {},
  SessionChangedError: class extends Error {},
  getRefreshToken: async () => null,
  setTokenPair: async () => true,
}));

const refusal = fixture.update_required;
const refusalBody = JSON.stringify({ detail: refusal.detail });

function answering(status: number, body: string): void {
  globalThis.fetch = jest.fn(async () => new Response(body, { status })) as typeof fetch;
}

/** The body is read off the caller's path: let it land. */
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

afterEach(() => resetUpdateRequiredForTest());

it("keeps the store links the API's refusal carries", () => {
  expect(refusal.status).toBe(426);
  expect(refusal.detail.code).toBe(UPDATE_REQUIRED_CODE);
  noteUpdateRequired(refusalBody);
  expect(updateRequiredLinks()).toEqual({
    appStore: refusal.detail.app_store_url,
    playStore: refusal.detail.play_store_url,
  });
});

it("takes only https store pages, and keeps the first refusal that names one", () => {
  const listener = jest.fn();
  const unsubscribe = subscribeUpdateRequired(listener);
  const noLinks = JSON.stringify({
    detail: { code: "update_required", message: "old", app_store_url: "javascript:alert(1)" },
  });
  noteUpdateRequired(noLinks);
  expect(updateRequiredLinks()).toEqual({ appStore: null, playStore: null });
  noteUpdateRequired(
    JSON.stringify({
      detail: { code: "update_required", message: "old", app_store_url: "https://", play_store_url: "https:///x" },
    }),
  );
  expect(updateRequiredLinks()).toEqual({ appStore: null, playStore: null });
  noteUpdateRequired(noLinks);
  expect(listener).toHaveBeenCalledTimes(1);
  // A screen with no button takes a later refusal's links, then keeps them.
  noteUpdateRequired(refusalBody);
  expect(updateRequiredLinks()?.appStore).toBe(refusal.detail.app_store_url);
  noteUpdateRequired(
    JSON.stringify({ detail: { code: "update_required", message: "x", play_store_url: "https://other.test" } }),
  );
  expect(updateRequiredLinks()?.playStore).toBe(refusal.detail.play_store_url);
  expect(listener).toHaveBeenCalledTimes(2);
  unsubscribe();
});

it.each([
  ["another code", JSON.stringify({ detail: { code: "unavailable", message: "down" } })],
  ["no code", JSON.stringify({ detail: "Upgrade Required" })],
  ["no JSON", "Upgrade Required"],
])("shows nothing for a body with %s", (_case, body) => {
  noteUpdateRequired(body);
  expect(updateRequiredLinks()).toBeNull();
});

it("a refused call shows the update screen, and its caller still gets the error", async () => {
  answering(426, refusalBody);
  const failed = await request("/chats", "token").catch((error: unknown) => error);
  await settle();
  expect(failed).toBeInstanceOf(ApiRequestError);
  expect((failed as ApiRequestError).code).toBe(UPDATE_REQUIRED_CODE);
  expect(updateRequiredLinks()?.playStore).toBe(refusal.detail.play_store_url);
});

it("a refused sign-in shows it too", async () => {
  answering(426, refusalBody);
  const response = await fetchWithTimeout("http://test.local/auth/google", { method: "POST" });
  await settle();
  expect(response.status).toBe(426);
  expect(await response.text()).toBe(refusalBody);
  expect(updateRequiredLinks()?.appStore).toBe(refusal.detail.app_store_url);
});

it("any other answer shows nothing", async () => {
  answering(503, JSON.stringify({ detail: { code: "update_required", message: "x" } }));
  await request("/chats", "token").catch(() => undefined);
  await settle();
  expect(updateRequiredLinks()).toBeNull();
});

it("reports a refusal it could not read, and shows nothing", async () => {
  const unreadable = new Error("body already read");
  const response = {
    status: 426,
    clone: () => ({ text: () => Promise.reject(unreadable) }),
  } as unknown as Response;
  await readUpdateRequired(response);
  expect(updateRequiredLinks()).toBeNull();
  expect(reportFailure).toHaveBeenCalledWith("update_required", unreadable);
});

it("fills in a store link a later refusal names that the screen has none for", () => {
  // Review of #3149: an iPhone shown only Google Play's link never took the App Store's.
  const only = (field: string, url: string) =>
    JSON.stringify({ detail: { code: "update_required", message: "old", [field]: url } });
  noteUpdateRequired(only("play_store_url", "https://play.google.com/store/apps/details?id=x"));
  expect(updateRequiredLinks()?.appStore).toBeNull();
  noteUpdateRequired(only("app_store_url", "https://apps.apple.com/app/x"));
  expect(updateRequiredLinks()?.appStore).toBe("https://apps.apple.com/app/x");
});

it("reads an upper-case scheme as https, as the API's boot check does", () => {
  // Review of #3149: "HTTPS://…" passed the boot check and left the screen with no button.
  noteUpdateRequired(
    JSON.stringify({ detail: { code: "update_required", message: "old", app_store_url: "HTTPS://apps.apple.com/app/x" } }),
  );
  expect(updateRequiredLinks()?.appStore).toBe("HTTPS://apps.apple.com/app/x");
});
