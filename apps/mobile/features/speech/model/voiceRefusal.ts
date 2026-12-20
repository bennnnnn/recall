import { CONSENT_REQUIRED_CODE } from "@/lib/api/consentRefusal";
import { isServiceUnavailable, NOT_IN_PLAN_CODE } from "@/lib/api/errorBody";

/**
 * A transcription the server refused, in the words for that refusal: the day's voice
 * input used up, too many recordings in a row, too many requests, voice paused while
 * spend is capped, or Recall down for now. Anything else keeps the dictation's own message.
 */

const VOICE_REFUSALS: Readonly<Record<string, string>> = {
  daily_limit: "chat.voice_daily_limit",
  speech_rate_limited: "chat.voice_rate_limited",
  voice_spend_cap: "chat.voice_paused",
  // The account's own daily usage limit: every paid feature of it waits for midnight UTC.
  user_spend_cap: "chat.user_spend_cap",
  // Any request over a limit (the API's request limiter, a refused refresh): it said "Could
  // not transcribe your recording", and a retry within the minute failed too. Not the
  // recordings' own limit, so not "Too many recordings".
  rate_limited: "common.rate_limited",
  // Voice input switched off on the server (the mint's and the upload's 404): said at the mint,
  // before a whole clip is recorded for an upload refused the same way.
  not_available: "chat.voice_input_off",
};

/** The refusal's code, read off any error that carries one. */
function errorCode(error: unknown): string {
  const code = error && typeof error === "object" && "code" in error ? error.code : null;
  return typeof code === "string" ? code : "";
}

/** The i18n key for a refused transcription, or undefined when it was not one of these. */
export function voiceRefusalKey(error: unknown): string | undefined {
  // A Redis outage said "Too many recordings in a row", then "Could not transcribe".
  return VOICE_REFUSALS[errorCode(error)] ?? (isServiceUnavailable(error) ? "common.service_unavailable" : undefined);
}

/** The plan has no voice input (403 `not_in_plan`): the plans open instead of a message. */
export function dictationNeedsPlan(error: unknown): boolean {
  return errorCode(error) === NOT_IN_PLAN_CODE;
}

const NETWORK_FAILED = /network request failed|failed to fetch|timeout|timed out|could not reach/i;

/**
 * What a failed dictation says, or null when it says nothing: a 403 `consent_required` has
 * already opened the consent step (`lib/api/client.ts`). Every 403 opened the plans instead,
 * this one too, so an account that had not agreed was offered an upgrade it did not need.
 */
export function dictationFailureKey(error: unknown): string | null {
  if (errorCode(error) === CONSENT_REQUIRED_CODE) return null;
  const refusal = voiceRefusalKey(error);
  if (refusal) return refusal;
  const message = error instanceof Error ? error.message : "";
  if (NETWORK_FAILED.test(message)) return "chat.voice_network_failed";
  if (message.includes("recording_empty")) return "chat.voice_recording_empty";
  if (message.includes("transcribe_empty")) return "chat.voice_transcribe_empty";
  return "chat.voice_transcribe_failed";
}

/**
 * Whether a live dictation that could not start records the clip instead. A server without
 * live dictation (`not_configured`: no key, or live dictation off; a dev server's mock still
 * answers an upload) or a call that could not be made does; a refusal the upload would meet
 * too (voice input off, the plan, consent, the day's cap, a limit) does not, and is said.
 */
export function liveDictationFallsBack(error: unknown): boolean {
  const code = errorCode(error);
  if (code === "not_configured") return true;
  if (code === NOT_IN_PLAN_CODE || code === CONSENT_REQUIRED_CODE) return false;
  return VOICE_REFUSALS[code] === undefined && !isServiceUnavailable(error);
}

/** A server that has no live dictation: expected, so the fallback reports nothing. */
export function liveDictationUnavailable(error: unknown): boolean {
  const code = errorCode(error);
  return code === "not_configured" || (error instanceof Error && error.message === "webrtc_unavailable");
}
