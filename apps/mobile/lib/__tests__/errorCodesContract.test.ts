/**
 * The phone's half of docs/fixtures/error_codes.json (code-health audit DUP-10). The API
 * test writes each refusal from a real request; here each reaches its reader by `code`,
 * so rewording the server's English changes nothing the phone does.
 */
import fixture from "../../../../docs/fixtures/error_codes.json";
import { AttachmentError, isUploadStillVerifying, presignFailure } from "@/features/attachments/model/attachmentErrors";
import { shareRefusal } from "@/features/sharing/model/shareRefusal";
import { accountExistsProvider } from "@/features/auth/model/accountExists";
import { accountDeleteFailure, isAccountDeleteComplete } from "@/lib/auth/accountDelete";
import { signInRefusalKey } from "@/features/auth/model/signInRefusal";
import { ApiRequestError } from "@/lib/api/client";
import { CONSENT_REQUIRED_CODE } from "@/lib/api/consentRefusal";
import { refusalCode, resolveChatError, resolvePictureRefusal } from "@/features/chat/model/errorMessage";
import { memoryFailure, memoryFailureKey } from "@/features/memory/model/memoryFailure";
import {
  liveTalkErrorGate,
  liveTalkGateMessageKey,
  liveTalkSaveEndsCall,
} from "@/features/speech/model/liveTalkLogic";
import { dictationFailureKey, dictationNeedsPlan, voiceRefusalKey } from "@/features/speech/model/voiceRefusal";

jest.mock("@/lib/config", () => ({ getApiUrl: () => "http://test.local" }));
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: () => 0,
  requireTokenSession: jest.fn(),
  SessionChangedError: class extends Error {},
  getRefreshToken: jest.fn(),
  setTokenPair: jest.fn(),
}));

type Refusal = { status: number; detail: unknown };
const refusals = fixture as Record<string, Refusal>;
const t = (key: string) => key;

function refused(name: string): ApiRequestError {
  const refusal = refusals[name];
  if (!refusal) throw new Error(`no ${name} in docs/fixtures/error_codes.json`);
  return new ApiRequestError(refusal.status, JSON.stringify({ detail: refusal.detail }));
}

it("reads every refusal's code and words from its body once", () => {
  for (const [name, refusal] of Object.entries(refusals)) {
    const error = refused(name);
    expect(error.message).not.toBe("");
    if (refusal.status !== 422) expect(error.code).toBe((refusal.detail as { code: string }).code);
  }
});

it("opens the consent screen on consent_required", () => {
  expect(refused("consent_required").code).toBe(CONSENT_REQUIRED_CODE);
});

it("reads a retried delete as done only on the server's account_deleted", () => {
  expect(isAccountDeleteComplete(refused("account_deleted"))).toBe(true);
  expect(isAccountDeleteComplete(refused("account_delete_unconfirmed"))).toBe(false);
});

it("offers the earlier way to sign in", () => {
  expect(accountExistsProvider(refused("account_exists"))).toBe("apple");
});

it.each([
  ["sign_in_rate_limited", "login.error_rate_limited"],
  // Dev login passes the request limiter: over its minute is the API's own coded 429.
  ["rate_limited", "login.error_rate_limited"],
  ["sign_in_unavailable", "login.error_unavailable"],
  // Dev login passes the request limiter: Redis down there is the API's own outage body.
  ["service_unavailable", "login.error_unavailable"],
  ["google_unavailable", "login.error_unavailable"],
  ["apple_unavailable", "login.error_unavailable"],
  ["google_token_invalid", "login.error_token_invalid"],
  ["apple_token_invalid", "login.error_token_invalid"],
  ["apple_key_unknown", "login.error_token_invalid"],
  ["google_email_unverified", "login.error_google_email_unverified"],
  ["apple_email_unverified", "login.error_apple_email_unverified"],
  ["google_email_missing", "login.error_google_email_missing"],
  ["apple_email_missing", "login.error_apple_email_missing"],
  ["apple_not_configured", "login.error_apple_not_configured"],
  ["dev_auth_disabled", "login.error_dev_disabled"],
])("words a refused sign-in: %s", (name, key) => {
  expect(signInRefusalKey(refused(name))).toBe(key);
});

it.each([
  ["presign_unsupported_type", "unsupported_type"],
  ["presign_too_large", "too_large"],
  ["presign_daily_limit", "daily_limit"],
  ["presign_messages_used", "messages_used"],
  ["presign_busy", "rate_limited"],
  ["presign_storage_full", "storage_full"],
  ["presign_paste_too_long", "paste_too_long"],
  // Switched off or no storage: its own line, no retry. Recall down: the app's usual line.
  ["presign_attachments_off", "attachments_off"],
  ["service_unavailable", "unavailable"],
])("names a refused upload: %s", (name, reason) => {
  const failure = presignFailure(refused(name));
  expect(failure).toBeInstanceOf(AttachmentError);
  expect((failure as AttachmentError).reason).toBe(reason);
});

it.each([
  ["image_daily_limit", false, "quota", "chat.image_daily_limit_free"],
  ["image_daily_limit", true, "notice", "chat.image_daily_limit_paid"],
  ["image_content_blocked", false, "notice", "chat.image_content_blocked"],
  // The day's spend cap: the server's English showed in every language. Redis down at its
  // read is the outage line; the outage answered the cap's 429, "temporarily unavailable".
  ["image_spend_cap", false, "generic", "chat.image_spend_cap"],
  ["service_unavailable", false, "generic", "common.service_unavailable"],
])("words a refused picture: %s (paid %s)", (name, isPaid, kind, words) => {
  const error = refused(name);
  // Every refusal from the picture endpoint is the picture's own (useChatImageGeneration).
  const code = refusalCode(error.code ?? undefined, "image_generation");
  expect(resolveChatError({ message: error.message, code, isPaid, t })).toEqual({ kind, message: words });
});

// What a picture card says, and whether its Retry could succeed (useChatImageGeneration).
// Pictures switched off and a request the server cannot use showed the English with a Retry
// that failed again; the account's own ceiling left Send on.
it.each([
  ["image_upstream_failed", { message: "chat.image_gen_failed", retryable: true }],
  ["image_not_available", { message: "chat.image_gen_failed", retryable: false }],
  ["image_invalid", { message: "chat.image_gen_failed", retryable: false }],
  ["user_spend_cap", { message: "chat.user_spend_cap", retryable: false, outOfMessages: true }],
])("words a refused picture card: %s", (name, expected) => {
  const error = refused(name);
  expect(resolvePictureRefusal({ message: error.message, code: error.code ?? undefined, isPaid: false, t }))
    .toEqual(expected);
});

it.each([
  ["dictation_daily_limit", "chat.voice_daily_limit"],
  ["dictation_rate_limited", "chat.voice_rate_limited"],
  ["voice_spend_cap", "chat.voice_paused"],
  // Redis down at the spend read answered the cap's 429: "Voice input is paused".
  ["service_unavailable", "common.service_unavailable"],
  // The request limiter's 429 and a refused refresh said "Could not transcribe your
  // recording": a retry within the minute failed too.
  ["rate_limited", "chat.rate_limited"],
  ["refresh_rate_limited", "chat.rate_limited"],
  // Voice input off: a codeless 404 the phone said as a failed recording.
  ["dictation_not_available", "chat.voice_input_off"],
])("words a refused dictation: %s", (name, words) => {
  expect(voiceRefusalKey(refused(name))).toBe(words);
});

// The provider gave no transcript: a codeless 502 said "Recall is unavailable".
it("says a recording the provider could not transcribe as a failed recording", () => {
  expect(voiceRefusalKey(refused("dictation_upstream_failed"))).toBeUndefined();
  expect(dictationFailureKey(refused("dictation_upstream_failed"))).toBe("chat.voice_transcribe_failed");
});

// Every 403 opened the plans, consent_required too, on top of the consent step: a refused
// consent now says nothing of its own, and only not_in_plan opens the plans.
it.each([
  ["consent_required", false, null],
  ["live_talk_not_in_plan", true, "chat.voice_transcribe_failed"],
])("sends a refused dictation 403 by its code: %s", (name, plans, words) => {
  expect(dictationNeedsPlan(refused(name))).toBe(plans);
  expect(dictationFailureKey(refused(name))).toBe(words);
});

// Every 503 said "Live talk isn't set up on this server yet", a Redis outage included.
it.each([
  ["service_unavailable", "outage", "common.service_unavailable"],
  ["live_talk_not_configured", "unconfigured", "chat.live_talk_not_configured"],
])("gates live talk on a refusal: %s", (name, gate, words) => {
  expect(liveTalkErrorGate(refused(name))).toBe(gate);
  expect(liveTalkGateMessageKey(liveTalkErrorGate(refused(name)))).toBe(words);
});

// Both said "Live talk isn't available in this version of the app. Update the app".
it.each([
  ["live_talk_upstream_failed", "connect_failed", "chat.live_talk_connect_failed"],
  ["live_talk_not_available", "off", "chat.live_talk_off"],
])("words a live talk start the app's age has nothing to do with: %s", (name, gate, words) => {
  expect(liveTalkErrorGate(refused(name))).toBe(gate);
  expect(liveTalkGateMessageKey(liveTalkErrorGate(refused(name)))).toBe(words);
});

// Every 403 opened the paywall, consent_required too, on top of the consent step.
it.each([
  ["live_talk_not_in_plan", "upgrade"],
  ["live_talk_consent_required", "consent"],
])("sends a refused live talk 403 by its code: %s", (name, gate) => {
  expect(liveTalkErrorGate(refused(name))).toBe(gate);
});

// Every 429 said "You've used this month's live talk minutes": a rate limit, the spend
// cap and a call's last save too.
it.each([
  ["live_talk_minutes_used", "limit", "chat.live_talk_limit_body"],
  ["live_talk_rate_limited", "rate_limited", "chat.live_talk_rate_limited"],
  ["live_talk_spend_cap", "paused", "chat.live_talk_paused"],
  ["live_talk_save_rate_limited", "rate_limited", "chat.live_talk_rate_limited"],
  ["live_talk_save_spend_cap", "paused", "chat.live_talk_paused"],
  ["live_talk_saves_used", "saves_used", "chat.live_talk_saves_used"],
  // The request limiter's 429: too many requests, as when it named no code.
  ["rate_limited", "rate_limited", "chat.live_talk_rate_limited"],
])("words a refused live talk 429 by its code: %s", (name, gate, words) => {
  expect(liveTalkErrorGate(refused(name))).toBe(gate);
  expect(liveTalkGateMessageKey(liveTalkErrorGate(refused(name)))).toBe(words);
});

// A save the plan or the session no longer allowed showed the server's English and kept
// the call open.
it.each([
  ["live_talk_save_not_in_plan", "upgrade"],
  ["live_talk_session_ended", "session_ended"],
])("ends the call on a save refused by its code: %s", (name, gate) => {
  expect(liveTalkErrorGate(refused(name))).toBe(gate);
  expect(liveTalkSaveEndsCall(liveTalkErrorGate(refused(name)))).toBe(true);
});

it.each([
  // Redis down at the write lock: it said "Memory is being updated".
  ["service_unavailable", "unavailable", "common.service_unavailable"],
  ["memory_busy", "busy", "memory.busy"],
  // The request limiter's 429 says wait, as the memory routes' own limit does; it said the
  // action failed ("Couldn't save. Try again."), and a retry within the minute failed too.
  ["rate_limited", "limited", "memory.limited"],
  // The memory routes' own hourly limit.
  ["memory_rate_limited", "limited", "memory.limited"],
  // A fact edited down to no words: it said "Could not save memory. Try again." forever.
  ["memory_empty", "empty", "memory.edit_empty"],
])("words a refused memory edit: %s", (name, failure, words) => {
  expect(memoryFailure(refused(name))).toBe(failure);
  expect(memoryFailureKey(memoryFailure(refused(name)), "memory.edit_failed")).toBe(words);
});

it("words a chat turn the API could not serve", () => {
  const error = refused("service_unavailable");
  expect(resolveChatError({ message: error.message, code: error.code ?? undefined, isPaid: false, t }))
    .toEqual({ kind: "generic", message: "common.service_unavailable" });
});

// Each 429 named no code: a refused Regenerate said "Couldn't reach the server"
// (chatTurnState's refusalReport). The request limiter's, the chat stream's own, and a
// refresh's, which fails every request that needs one until its wait ends (lib/api/client.ts).
it.each(["rate_limited", "chat_rate_limited", "refresh_rate_limited"])("words a chat turn over a limit: %s", (name) => {
  const error = refused(name);
  expect(resolveChatError({ message: error.detail, code: error.code ?? undefined, isPaid: false, t }))
    .toEqual({ kind: "generic", message: "chat.rate_limited" });
});

// The account delete refused while Redis is down (the usage carry-over, the session purge)
// said "Could not delete your account", not that Recall was unavailable for a moment.
it.each([
  ["service_unavailable", "unavailable"],
  ["rate_limited", "failed"],
])("words a refused account delete: %s", (name, failure) => {
  expect(accountDeleteFailure(refused(name))).toBe(failure);
});

// Review of #2834: the phone switches on these codes; a renamed one must fail here.
it("asks an upload's confirm again while the server is still checking it, after its Retry-After", () => {
  expect(isUploadStillVerifying(refused("upload_verifying"))).toBe(true);
  expect((refusals.upload_verifying as Refusal & { retry_after: string }).retry_after).toBe("2");
});

it("says why a link was not made, with Retry only where asking again can work", () => {
  expect(shareRefusal(refused("share_limit"))).toEqual({ key: "share.link_limit", retry: false });
  expect(shareRefusal(refused("share_rate_limited"))).toEqual({ key: "share.link_rate_limited", retry: false });
  expect(shareRefusal(refused("rate_limited"))).toEqual({ key: "chat.rate_limited", retry: true });
});
