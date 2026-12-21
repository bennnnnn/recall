import { UNAVAILABLE_CODE } from "@/lib/api/errorBody";

type ChatErrorKind =
  | "quota"
  | "model_unavailable"
  | "busy"
  | "send_rejected"
  | "attachment_rejected"
  /** Said and dismissed: nothing to retry or buy (a refused picture, a paid plan's cap). */
  | "notice"
  | "generic";

/**
 * The code a refusal is worded by. A `daily_limit` or `spend_cap` names its feature: a
 * picture's own cap is not the day's chat allowance running out, nor every message paused.
 */
export function refusalCode(code: string | undefined, feature: unknown): string | undefined {
  if (feature !== "image_generation") return code;
  if (code === "daily_limit") return "image_daily_limit";
  // A picture made in a chat turn (Regenerate on a picture, a send read as a picture) that failed.
  if (code === "failed") return "image_failed";
  return code === "spend_cap" ? "image_spend_cap" : code;
}

/**
 * The spend limits (modules/chat/turn_resources.py; a picture's in
 * modules/images/generation.py): the plan's share of today's spend, a picture's, and the
 * account's own daily usage limit (`user_spend_cap`, a message's or a picture's alike). Their
 * English showed in every language.
 */
const SPEND_CAP_KEYS: Readonly<Record<string, string>> = {
  spend_cap: "chat.spend_cap",
  image_spend_cap: "chat.image_spend_cap",
  user_spend_cap: "chat.user_spend_cap",
};

/**
 * A turn that failed for no reason the user can act on (the chat or its message gone, an
 * image service failure, anything unexpected), a deploy, a reply that did not save.
 */
const TURN_FAILURE_KEYS: Readonly<Record<string, string>> = {
  failed: "chat.error_generic",
  // The same picture failure the composer's pictures say ("Couldn't create the image").
  image_failed: "chat.image_gen_failed",
  not_found: "chat.error_generic",
  server_restarting: "chat.server_restarting",
  reply_not_saved: "chat.reply_not_saved",
};

export type ResolvedChatError = {
  kind: ChatErrorKind;
  message: string;
  /** The day's messages, or the day's spend, are used up (not a picture's limit): Send waits
   * for the next day. */
  outOfMessages?: boolean;
};

export function resolveChatError(options: {
  message: string;
  code?: string;
  isPaid: boolean;
  t: (key: string) => string;
}): ResolvedChatError {
  const text = options.message.trim();

  if (options.code === "attachment_rejected") {
    return { kind: "attachment_rejected", message: options.t("chat.attachment_rejected") };
  }
  if (options.code === "send_uncertain") {
    return { kind: "send_rejected", message: options.t("chat.delivery_uncertain") };
  }
  if (options.code === "send_rejected") {
    return { kind: "send_rejected", message: options.t("chat.send_rejected") };
  }
  if (options.code === "busy") {
    return { kind: "busy", message: options.t("chat.busy") };
  }
  if (options.code === "model_unavailable") {
    return { kind: "model_unavailable", message: options.t("chat.model_unavailable") };
  }
  // A model the user's plan does not offer (modules/chat/model_routing/choice.py): its
  // English named an internal alias in every language. The same way out: choose another.
  if (options.code === "unknown_model") {
    return { kind: "model_unavailable", message: options.t("chat.unknown_model") };
  }
  // Recall's database or Redis is down (the socket's frame, a 503's body): its own words,
  // translated, where the server's English showed.
  if (options.code === UNAVAILABLE_CODE) {
    return { kind: "generic", message: options.t("common.service_unavailable") };
  }
  // Over a request limit: the API's request limiter (core/rest_rate_limit.py), the socket's
  // frame flood. Its English showed, or "Couldn't reach the server" before the 429 named a code.
  if (options.code === "rate_limited") {
    return { kind: "generic", message: options.t("common.rate_limited") };
  }
  // The turn's own failures (modules/chat/transport/stream_events.py): their English showed.
  const failureKey = TURN_FAILURE_KEYS[options.code ?? ""];
  if (failureKey) return { kind: "generic", message: options.t(failureKey) };
  const capKey = SPEND_CAP_KEYS[options.code ?? ""];
  // A spend cap is said, with nothing to retry (review, 2026-12-04: "wait a moment, then
  // retry" was refused again forever). The account's own ceiling lasts until the daily reset,
  // so Send waits for the next day as at the day's messages. Recall's own daily cap is no
  // limit of the user's: it pauses Free, not Pro, and lifts the day the owner raises it, so
  // Send stays and each refused send comes back to the composer with this notice.
  // A picture's cap keeps its Retry on the picture's card: it is "try again later".
  if (capKey) {
    if (options.code === "image_spend_cap") return { kind: "generic", message: options.t(capKey) };
    return options.code === "user_spend_cap"
      ? { kind: "notice", message: options.t(capKey), outOfMessages: true }
      : { kind: "notice", message: options.t(capKey) };
  }
  if (options.code === "image_daily_limit") {
    // A free plan can buy more pictures; a paid one waits for tomorrow.
    return options.isPaid
      ? { kind: "notice", message: options.t("chat.image_daily_limit_paid") }
      : { kind: "quota", message: options.t("chat.image_daily_limit_free") };
  }
  if (options.code === "content_blocked") {
    return { kind: "notice", message: options.t("chat.image_content_blocked") };
  }
  if (options.code === "quota_exceeded" || options.code === "daily_limit") {
    return {
      kind: "quota",
      message: options.t(options.isPaid ? "chat.quota_exceeded_pro" : "chat.quota_exceeded_free"),
      outOfMessages: true,
    };
  }
  // A coded refusal with no words of its own here (the socket's `auth_timeout`,
  // `missing_token`, `invalid`): its English showed in every
  // language. Only an uncoded message (the phone's own, already translated) is shown as it is.
  if (options.code || !text || text.startsWith("{") || text.startsWith("[")) {
    return { kind: "generic", message: options.t("chat.error_generic") };
  }
  return { kind: "generic", message: text };
}

/** A picture refusal and whether asking again could go differently (`resolvePictureRefusal`). */
type PictureRefusal = {
  message: string;
  retryable: boolean;
  /** The account's own day is used up (`user_spend_cap`): Send waits for tomorrow, as after a
   * send refused the same way. */
  outOfMessages?: boolean;
};

/**
 * Refusals of POST /images/generate (modules/images/generation.py) that a retry meets the same
 * way, with no words of their own: pictures switched off on the server (`not_available`) and a
 * request it cannot use, such as its reference photos (`invalid`). They showed the English with
 * a Retry that failed again.
 */
const PICTURE_UNUSABLE_CODES = new Set(["not_available", "invalid"]);

/** A refusal of POST /images/generate in the phone's words. Every one is the picture's own:
 * its `daily_limit` and `spend_cap` are the picture's caps (`refusalCode`). */
export function resolvePictureRefusal(options: {
  message: string;
  code?: string;
  isPaid: boolean;
  t: (key: string) => string;
}): PictureRefusal {
  // The image service failed (its 502): the picture's own line, where its English showed.
  if (options.code === "upstream_failed") return { message: options.t("chat.image_gen_failed"), retryable: true };
  if (PICTURE_UNUSABLE_CODES.has(options.code ?? "")) {
    return { message: options.t("chat.image_gen_failed"), retryable: false };
  }
  const resolved = resolveChatError({ ...options, code: refusalCode(options.code, "image_generation") });
  // The chat's catch-all ("Couldn't get a reply") names a reply: a picture's own failure line.
  const message = resolved.message === options.t("chat.error_generic") ? options.t("chat.image_gen_failed") : resolved.message;
  // A spent allowance or a refused picture (the chat's quota and notice kinds) fails again.
  const retryable = resolved.kind !== "quota" && resolved.kind !== "notice";
  return resolved.outOfMessages ? { message, retryable, outOfMessages: true } : { message, retryable };
}
