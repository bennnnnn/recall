import { ApiRequestError, isServiceUnavailable } from "@/lib/api/errorBody";
import { isServerUnreachable } from "@/lib/api/deadline";
import { MAX_ATTACHMENT_MEGABYTES } from "@/features/attachments/model/attachmentLimits";
import { PASTE_MAX_PAGES } from "@/features/attachments/model/pastedText";
import { shareFailureKey } from "@/lib/share/unavailable";
import type { Translate } from "@/lib/i18n/translate";
import { noAnswerKey } from "@/lib/network/connectionLine";

/** Why an attachment could not be picked or uploaded. Each reason has one message. */
export type AttachmentFailure =
  | "too_large"
  | "unsupported_type"
  | "unreadable"
  | "changed"
  | "upload_failed"
  | "daily_limit"
  | "messages_used"
  | "rate_limited"
  | "storage_full"
  | "attachments_off"
  | "unavailable"
  | "paste_too_long";

export class AttachmentError extends Error {
  readonly reason: AttachmentFailure;
  constructor(reason: AttachmentFailure, readonly limitBytes?: number) {
    super(`ATTACHMENT_${reason.toUpperCase()}`);
    this.name = "AttachmentError";
    this.reason = reason;
  }
}

/** The user cancelled the upload (Cancel in the composer): nothing to report or say. */
export class UploadCancelledError extends Error {
  constructor() {
    super("UPLOAD_CANCELLED");
    this.name = "UploadCancelledError";
  }
}

export function isUploadCancelled(error: unknown): boolean {
  return error instanceof UploadCancelledError;
}

const MESSAGE_KEYS: Record<AttachmentFailure, string> = {
  too_large: "chat.attach_too_large",
  unsupported_type: "chat.attach_unsupported_type",
  unreadable: "chat.attach_unreadable",
  changed: "chat.attach_changed",
  upload_failed: "chat.attach_upload_failed",
  daily_limit: "chat.attach_daily_limit",
  // A plan whose uploads follow its messages: the day's messages are used up, the chat's own line.
  messages_used: "chat.quota_exceeded_free",
  // Over a request limit, or another upload of the account's still presigning.
  rate_limited: "common.rate_limited",
  storage_full: "chat.attach_storage_full",
  // Uploads switched off, or no storage behind them: no outage, so nothing to retry.
  attachments_off: "chat.attach_off",
  // Recall down at the presign (503 `unavailable`, or a gateway's codeless 502–504): the app's usual line.
  unavailable: "common.service_unavailable",
  paste_too_long: "chat.paste_too_long",
};

/**
 * The toast for a failed pick or upload. No answer from Recall (offline at the presign)
 * is the unreachable line, as everywhere else; it said "Could not attach". Anything else
 * untyped is the generic message, never raw text.
 */
export function attachmentErrorMessage(error: unknown, t: Translate, plan?: { isPaid: boolean }): string {
  if (isServerUnreachable(error)) return t("common.unreachable");
  if (!(error instanceof AttachmentError)) return t("chat.attach_failed");
  // A full Library on Free: the server's own words, which offer more room with an upgrade.
  if (error.reason === "storage_full" && plan?.isPaid === false) return t("chat.attach_storage_full_free");
  const limit = error.limitBytes === undefined ? MAX_ATTACHMENT_MEGABYTES : error.limitBytes / (1024 * 1024);
  return t(MESSAGE_KEYS[error.reason], { limit, pages: PASTE_MAX_PAGES });
}

/** An upload refused for this reason (`presignFailure`). */
export function isAttachmentFailure(error: unknown, reason: AttachmentFailure): boolean {
  return error instanceof AttachmentError && error.reason === reason;
}

/** Refusals of a profile photo's upload that say why, as the composer's do. */
const PROFILE_PHOTO_REFUSALS: ReadonlySet<AttachmentFailure> = new Set<AttachmentFailure>([
  "storage_full", "rate_limited", "unsupported_type", "too_large", "attachments_off", "unavailable",
]);

/**
 * A profile photo that could not be saved. A refused upload says why (a full Library, too many
 * requests, a type or size it cannot take, uploads off, Recall down); every one of them said
 * "Please try again", and asking again met the same refusal. Anything else is the photo's line.
 * A full Library on Free says what the chat's upload says: more room comes with an upgrade.
 */
export function profilePhotoFailureMessage(error: unknown, t: Translate, plan?: { isPaid: boolean }): string {
  if (error instanceof AttachmentError && PROFILE_PHOTO_REFUSALS.has(error.reason)) {
    return attachmentErrorMessage(error, t, plan);
  }
  return t("settings.photo_update_failed");
}

/**
 * The toast for a file another app opened in Recall that could not be attached. Its own
 * words for an unreadable one, "Try again from the other app": nothing here was picked.
 */
export function openedFileErrorMessage(error: unknown, t: Translate): string {
  if (error instanceof AttachmentError && error.reason === "unreadable") return t("chat.opened_file_unreadable");
  return attachmentErrorMessage(error, t);
}

/**
 * The words for a failed action on a stored file (the Library's share, attach and delete; a
 * PDF card's share), always the phone's own. A refusal from the API: over a request limit,
 * Recall down, or the action's own line. Its English showed ("Too many requests. Please
 * slow down.", a delete's "Not found"). No answer from Recall is the unreachable line; a
 * build that cannot share files says to update the app; any other failure on this phone
 * (a file it could not fetch, open or share) is the action's own. Their English showed too:
 * "Could not reach the Recall server…", "Could not attach", "Could not open this
 * attachment.", "Network request failed". `unreachableKey`: the no-answer line the caller
 * found (`noAnswerKey`: offline or Raylem out of reach).
 */
export function libraryActionMessage(
  error: unknown,
  fallbackKey: string,
  t: Translate,
  unreachableKey = "common.unreachable",
): string {
  if (error instanceof ApiRequestError) {
    if (error.code === "rate_limited") return t("common.rate_limited");
    return t(isServiceUnavailable(error) ? "common.service_unavailable" : fallbackKey);
  }
  return t(shareFailureKey(error, isServerUnreachable(error) ? unreachableKey : fallbackKey));
}

/** `libraryActionMessage`, with a request that got no answer checked against the connection
 * first (`noAnswerKey`): offline, it says so, not that Raylem could not be reached. */
export async function libraryFailureMessage(error: unknown, fallbackKey: string, t: Translate): Promise<string> {
  const noAnswer = !(error instanceof ApiRequestError) && isServerUnreachable(error);
  return libraryActionMessage(error, fallbackKey, t, noAnswer ? await noAnswerKey() : undefined);
}

/**
 * Another request is still checking an upload's file (409 `upload_verifying`, apps/api
 * modules/attachments/workflow.py): the file is fine and its confirm is asked again.
 */
export function isUploadStillVerifying(error: unknown): error is ApiRequestError {
  return error instanceof ApiRequestError && error.status === 409 && error.code === "upload_verifying";
}

/** The fields FastAPI's validation refused: each error's `loc`, last part. */
function refusedFields(error: ApiRequestError): string[] {
  const errors = error.fields.errors;
  if (!Array.isArray(errors)) return [];
  return errors.map((item) => {
    const loc = (item as { loc?: unknown } | null)?.loc;
    return Array.isArray(loc) ? String(loc[loc.length - 1]) : "";
  });
}

/**
 * Presign refusals named by the API's codes (modules/attachments/upload.py,
 * docs/fixtures/error_codes.json); the schema's cap on `size_bytes` is FastAPI's 422.
 * Recall down is the app's usual line; uploads switched off (503 `attachments_off`) say so,
 * never "check your connection". Any other API refusal is a failed upload; a non-API
 * error (session change, network) passes through unchanged.
 */
export function presignFailure(error: unknown): unknown {
  if (!(error instanceof ApiRequestError)) return error;
  if (error.code === "daily_limit") return new AttachmentError("daily_limit");
  if (error.code === "quota_exceeded") return new AttachmentError("messages_used");
  if (error.code === "rate_limited") return new AttachmentError("rate_limited");
  if (error.code === "storage_full") return new AttachmentError("storage_full");
  if (error.code === "attachments_off") return new AttachmentError("attachments_off");
  if (isServiceUnavailable(error)) return new AttachmentError("unavailable");
  if (error.code === "unsupported_type") return new AttachmentError("unsupported_type");
  if (error.code === "paste_too_long") return new AttachmentError("paste_too_long");
  if (error.code === "invalid_size" || refusedFields(error).includes("size_bytes")) {
    return new AttachmentError("too_large");
  }
  return new AttachmentError("upload_failed");
}

export type AttachmentIndexStatus = {
  indexed: boolean;
  failed: boolean;
  partial?: boolean;
  checking?: boolean;
  missing?: boolean;
  pagesRead?: number;
  totalPages?: number;
  /** The name it was uploaded with, once the server has answered; a sent message links only the file. */
  fileName?: string | null;
};

/** Only the server can say a document was unreadable or incompletely read. */
export function documentStatusLabel(
  status: AttachmentIndexStatus, label: string, t: Translate,
): string {
  if (status.missing) return t("chat.file_missing");
  if (status.checking) return t("chat.checking_file");
  if (status.failed) return t("chat.file_index_failed");
  if (status.partial) {
    const { pagesRead, totalPages } = status;
    // No page counted read (one cut off at its token budget is kept but not counted): no count.
    return pagesRead && totalPages && pagesRead < totalPages
      ? t("chat.file_partial_pages", { read: pagesRead, total: totalPages })
      : t("chat.file_partial");
  }
  return status.indexed ? label : t("chat.file_indexing");
}
