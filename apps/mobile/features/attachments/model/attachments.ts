import * as DocumentPicker from "expo-document-picker";
import * as ImagePicker from "expo-image-picker";
import { Directory, File, Paths } from "expo-file-system";

import { accountTransfer } from "@/lib/auth/accountTransfer";
import { untilAborted } from "@/lib/api/deadline";
import { ApiRequestError } from "@/lib/api/errorBody";
import { api } from "@/lib/api";
import { type AttachmentTransfer, uploadAttachmentBytes, type UploadPurpose } from "@/features/attachments/api";
import { uploadAttachmentFile } from "@/features/attachments/model/uploadTransfer";
import { AttachmentError, presignFailure, UploadCancelledError } from "@/features/attachments/model/attachmentErrors";
import { confirmUpload } from "@/features/attachments/model/confirmUpload";
import { DOCUMENT_MIME_TYPES, MAX_ATTACHMENT_BYTES } from "@/features/attachments/model/attachmentLimits";
import { localFileSize, preparePickedAsset, type PickedAsset } from "@/features/attachments/model/attachmentPrep";
import { adoptLocalCopy, discardLocalCopy } from "@/features/attachments/model/localAttachmentFile";
import { isServerAttachmentUri } from "@/features/attachments/model/attachmentUri";
import {
  isPastedText,
  PASTED_TEXT_CONTENT_TYPE,
  PASTED_TEXT_FILE_NAME,
  pastedTextPreview,
} from "@/features/attachments/model/pastedText";
import { PASTED_TEXT_DIRECTORY } from "@/lib/accountFiles";
import { charCount } from "@/lib/charCount";
import { getSessionGeneration, requireTokenSession, SessionChangedError } from "@/lib/auth/session";
import { cameraPermissionNeedsSettings } from "@/lib/cameraPermission";
import { sleep } from "@/lib/scheduleTimeout";

export type AttachmentKind = "image" | "file";

export type PendingAttachment = {
  localUri: string;
  contentType: string;
  fileName: string;
  kind: AttachmentKind;
  /** Dimensions of a square-crop library selection before profile preparation. */
  imageSize?: { width: number; height: number };
  /** Library item already on the server — skip re-upload; the API clones if linked. */
  existingAttachmentId?: string;
  /** The composer uploaded `existingAttachmentId` and no message links it, so dropping the draft cancels it. */
  uploadedForDraft?: boolean;
  /** Text pasted into the composer and sent as this file (pastedText.ts): its length and first words. */
  pasted?: { chars: number; preview: string };
};

let nativePickerActive = false;
let nativePickerGeneration = 0;

/** Hung native pickers must not leave picking dead for the rest of the session. */
const NATIVE_PICKER_WATCHDOG_MS = 60_000;

export class NativePickerBusyError extends Error {
  constructor() {
    super("NATIVE_PICKER_BUSY");
    this.name = "NativePickerBusyError";
  }
}

export class NativePickerTimeoutError extends Error {
  constructor() {
    super("NATIVE_PICKER_TIMEOUT");
    this.name = "NativePickerTimeoutError";
  }
}

export class PhotoLibraryPermissionError extends Error {
  readonly needsSettings: boolean;
  constructor(needsSettings: boolean) {
    super("PHOTO_LIBRARY_PERMISSION");
    this.name = "PhotoLibraryPermissionError";
    this.needsSettings = needsSettings;
  }
}

function isPickerConflictError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error);
  return message.toLowerCase().includes("document picking in progress");
}

async function withNativePicker<T>(run: () => Promise<T>): Promise<T | null> {
  if (nativePickerActive) throw new NativePickerBusyError();
  nativePickerActive = true;
  const generation = ++nativePickerGeneration;
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    let lastError: unknown;
    const runWithRetries = async () => {
      for (let attempt = 0; attempt < 4; attempt += 1) {
        try {
          return await run();
        } catch (error) {
          lastError = error;
          if (!isPickerConflictError(error) || attempt === 3) throw error;
          await sleep(300 * (attempt + 1));
        }
      }
      throw lastError;
    };
    return await Promise.race([
      runWithRetries(),
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => {
          if (generation === nativePickerGeneration) {
            reject(new NativePickerTimeoutError());
          }
        }, NATIVE_PICKER_WATCHDOG_MS);
      }),
    ]);
  } finally {
    if (timer !== undefined) clearTimeout(timer);
    if (generation === nativePickerGeneration) {
      nativePickerActive = false;
    }
  }
}

function guessKind(contentType: string): AttachmentKind {
  return contentType.startsWith("image/") ? "image" : "file";
}

function normalizeContentType(mimeType: string | null | undefined, uri: string): string {
  const base = (mimeType ?? "").split(";")[0].trim().toLowerCase();
  if (base && base !== "application/octet-stream") {
    if (base === "image/jpg" || base === "image/pjpeg") return "image/jpeg";
    return base;
  }
  const ext = uri.split("?")[0]?.split(".").pop()?.toLowerCase();
  const documentTypes: Record<string, string> = {
    pdf: "application/pdf", txt: "text/plain", md: "text/markdown",
    csv: "text/csv", json: "application/json",
    docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  };
  if (ext && documentTypes[ext]) return documentTypes[ext];
  if (ext === "heic") return "image/heic";
  if (ext === "heif") return "image/heif";
  if (ext === "png") return "image/png";
  if (ext === "webp") return "image/webp";
  if (ext === "gif") return "image/gif";
  if (ext === "jpg" || ext === "jpeg") return "image/jpeg";
  return "application/octet-stream";
}

/**
 * A pick, or a file another app opened in Recall (openedDocumentCopy.ts), as a composer
 * attachment: its type normalized, then prepared and checked like every pick.
 */
export async function assetToPending(asset: PickedAsset): Promise<PendingAttachment> {
  return preparePickedAsset({
    ...asset,
    contentType: normalizeContentType(asset.contentType, asset.fileName || asset.uri),
  });
}

/**
 * A draft attachment nobody will send: remove its temporary copy and, with the
 * session's token, the upload made for it. A Library pick keeps its row.
 */
export function discardDraftAttachment(token: string | null, attachment: PendingAttachment | null): void {
  if (!attachment) return;
  discardLocalCopy(attachment.localUri);
  if (token && attachment.uploadedForDraft && attachment.existingAttachmentId) {
    void api.cancelAttachment(token, attachment.existingAttachmentId).catch(() => {
      // Best-effort: the server reaps unlinked uploads.
    });
  }
}

/**
 * What a message with only an attachment asks. A photo or a paste asks nothing more: the
 * pasted text is the message, read as the same words typed would be.
 */
function defaultAttachmentPrompt(pending: PendingAttachment): string {
  return pending.kind === "image" || isPastedText(pending) ? "" : "Summarize this file.";
}

/** Text sent to the API for a message that may include an attachment. */
export function messageTextForSend(
  text: string,
  attached: PendingAttachment | null | undefined,
): string {
  const trimmed = text.trim();
  if (trimmed) return trimmed;
  if (!attached) return "";
  return defaultAttachmentPrompt(attached);
}

/**
 * The paste written to a file in the cache and described as a composer attachment. The
 * file is the composer's own copy: dropping the draft deletes it, and the launch sweep and
 * sign-out clear any left behind (lib/accountFiles.ts). Throws when it cannot be written.
 */
export function pastedTextAttachment(text: string): PendingAttachment {
  const directory = new Directory(Paths.cache, PASTED_TEXT_DIRECTORY);
  directory.create({ idempotent: true, intermediates: true });
  const unique = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  const file = new File(directory, `paste-${unique}.txt`);
  file.create();
  file.writeSync(text);
  adoptLocalCopy(file.uri);
  return {
    localUri: file.uri,
    contentType: PASTED_TEXT_CONTENT_TYPE,
    fileName: PASTED_TEXT_FILE_NAME,
    kind: "file",
    pasted: { chars: charCount(text), preview: pastedTextPreview(text) },
  };
}

async function ensureSquareCropPermission(): Promise<void> {
  const current = await ImagePicker.getMediaLibraryPermissionsAsync();
  if (current.granted) return;
  // Refused before: the phone shows no prompt, and only Settings can allow it.
  if (cameraPermissionNeedsSettings(current)) throw new PhotoLibraryPermissionError(true);
  // A no on the phone's prompt just now is the user's answer: nothing more is said.
  if (!(await ImagePicker.requestMediaLibraryPermissionsAsync()).granted) {
    throw new PhotoLibraryPermissionError(false);
  }
}

export async function pickFromPhotoLibrary(
  options: { squareCrop?: boolean } = {},
): Promise<PendingAttachment | null> {
  return withNativePicker(async () => {
    // The system Photos picker does not need library permission. Checking
    // first turned a denied status into Settings instead of the picker.
    // The square crop editor still uses the legacy picker, which does need it.
    if (options.squareCrop) await ensureSquareCropPermission();

    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ["images"],
      quality: options.squareCrop ? 0.85 : 1,
      allowsEditing: options.squareCrop ?? false,
      ...(options.squareCrop ? { aspect: [1, 1] as [number, number] } : {}),
    });

    if (result.canceled || !result.assets[0]) return null;

    const asset = result.assets[0];
    const fileName = asset.fileName ?? `photo-${Date.now()}.jpg`;
    if (options.squareCrop) {
      // Profile preparation validates size and performs the final JPEG conversion.
      // Avoid a separate full-size HEIC conversion before those checks.
      const contentType = normalizeContentType(asset.mimeType, fileName || asset.uri);
      return {
        localUri: asset.uri,
        contentType,
        fileName,
        kind: guessKind(contentType),
        imageSize: { width: asset.width, height: asset.height },
      };
    }
    return await assetToPending({ uri: asset.uri, contentType: asset.mimeType ?? "", fileName });
  });
}

async function pickDocumentWithTypes(types: string[]): Promise<PendingAttachment | null> {
  return withNativePicker(async () => {
    const { boundedPickerCopy } = await import("@/features/attachments/model/pickerCopy");
    const copy = boundedPickerCopy();
    const result = await DocumentPicker.getDocumentAsync({
      type: types,
      copyToCacheDirectory: !copy,
      multiple: false,
    });

    if (result.canceled || !result.assets[0]) return null;

    const asset = result.assets[0];
    const fileName = asset.name || "file";
    const contentType = normalizeContentType(asset.mimeType, fileName);
    const uri = copy ? await copy(asset, contentType.startsWith("image/")) : asset.uri;
    return await preparePickedAsset({ uri, contentType, fileName });
  });
}

/** Native Files picker for scanner images; it never requests photo-library access. */
export async function pickImageDocument(): Promise<PendingAttachment | null> {
  return pickDocumentWithTypes(["image/*"]);
}

export async function pickDocument(): Promise<PendingAttachment | null> {
  return pickDocumentWithTypes(["image/*", ...DOCUMENT_MIME_TYPES]);
}

export async function uploadChatAttachment(
  token: string,
  pending: PendingAttachment,
  purpose: UploadPurpose = "chat",
  transfer: AttachmentTransfer = {},
): Promise<string> {
  // The composer and image generator already own cancellable transfers.
  // Other callers, including profile photos, need sign-out cancellation too.
  if (transfer.signal) return upload(token, pending, purpose, transfer);
  const { controller, release } = accountTransfer();
  try {
    return await upload(token, pending, purpose, { ...transfer, signal: controller.signal });
  } finally {
    release();
  }
}

/** A refund's one retry waits at most this, whatever Retry-After the server names. */
const REFUND_RETRY_MAX_MS = 5000;
/** Refunds still under way, each with its sign-in: the next upload of that sign-in waits for them. */
const refunds = new Set<{ generation: number; done: Promise<void> }>();

/** Refund an unlinked upload outside the send path, scoped to the original account. */
async function refundUpload(token: string, id: string, generation: number): Promise<void> {
  for (let attempt = 0; attempt < 2 && generation === getSessionGeneration(); attempt++) {
    try {
      await api.cancelAttachment(token, id);
      return;
    } catch (error) {
      if (attempt || (error instanceof ApiRequestError && error.status < 500 && error.status !== 429)) return;
      const wait = error instanceof ApiRequestError ? error.retryAfterMs ?? 2000 : 2000;
      await sleep(Math.min(wait, REFUND_RETRY_MAX_MS));
    }
  }
}

/**
 * Keep `work` (a refund, or a presign then its refund) as under way until it settles. A presign
 * that failed committed nothing to refund: settled is all a resend waits for.
 */
function trackRefund(generation: number, work: Promise<unknown>): void {
  const refund = { generation, done: Promise.allSettled([work]).then(() => { refunds.delete(refund); }) };
  refunds.add(refund);
}

function startRefund(token: string, id: string, generation: number): void {
  trackRefund(generation, refundUpload(token, id, generation));
}

/** A resend waits at most this for refunds: one stuck no longer than that holds no send. */
const REFUND_WAIT_MAX_MS = 10_000;

/**
 * The server counts a pending upload's bytes until its refund lands: a resend waits for this
 * sign-in's refunds under way, at most `REFUND_WAIT_MAX_MS`. Null when none is under way.
 */
function refundsLanded(generation: number): Promise<void> | null {
  const mine = [...refunds].filter((refund) => refund.generation === generation).map((refund) => refund.done);
  if (!mine.length) return null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const capped = new Promise<void>((resolve) => { timer = setTimeout(resolve, REFUND_WAIT_MAX_MS); });
  return Promise.race([Promise.all(mine).then(() => undefined), capped]).finally(() => clearTimeout(timer));
}

/**
 * The cache file a restored Library document is read from stays out of the cache's eviction
 * for the upload's life and no longer: its lease ends with the upload, sent, failed or cancelled
 * (a transfer that finished was never aborted, so a lease on its signal outlived it).
 */
async function upload(token: string, pending: PendingAttachment, purpose: UploadPurpose, transfer: AttachmentTransfer) {
  const lease = new AbortController();
  const end = () => lease.abort();
  transfer.signal?.addEventListener("abort", end, { once: true });
  try {
    return await uploadLeased(token, pending, purpose, transfer, lease.signal);
  } finally {
    transfer.signal?.removeEventListener("abort", end);
    lease.abort();
  }
}

/**
 * A rejected Library id was removed on restore. Only an explicit re-send needs local bytes,
 * and the cached original may still be available: a draft naming the API's copy is
 * downloaded first, under the upload's lease.
 */
async function withLocalBytes(
  token: string, pending: PendingAttachment, lease: AbortSignal, requireCurrent: () => void,
): Promise<PendingAttachment> {
  if (pending.kind !== "file" || !isServerAttachmentUri(pending.localUri)) return pending;
  const { ensureLocalAttachmentFile } = await import("@/features/attachments/model/downloadChatAttachment");
  requireCurrent();
  const localUri = await ensureLocalAttachmentFile({
    uri: pending.localUri, token, fileName: pending.fileName, signal: lease,
  }).catch((error: unknown) => {
    requireCurrent();
    throw error;
  });
  requireCurrent();
  return { ...pending, localUri };
}

async function uploadLeased(
  token: string, pending: PendingAttachment, purpose: UploadPurpose, transfer: AttachmentTransfer, lease: AbortSignal,
) {
  requireTokenSession(token);
  const generation = getSessionGeneration();
  // Every step after the presign stops on a sign-out, and on Cancel: one tapped after the
  // file is up (its confirm still on its way) still gives the draft back, the upload refunded.
  const requireCurrent = () => {
    if (generation !== getSessionGeneration()) throw new SessionChangedError();
    if (transfer.signal?.aborted) throw new UploadCancelledError();
  };
  requireCurrent();
  if (pending.existingAttachmentId) return pending.existingAttachmentId;
  pending = await withLocalBytes(token, pending, lease, requireCurrent);
  const sizeBytes = localFileSize(pending.localUri);
  // Picks are checked when chosen; a restored or Library draft is checked here, before presign.
  if (sizeBytes > MAX_ATTACHMENT_BYTES) throw new AttachmentError("too_large");
  const { signal } = transfer;
  const cancellable = <T>(job: Promise<T>) => signal ? untilAborted(job, signal) : job;
  // A Cancel then Send again near the Library's limit: the cancelled upload's bytes go first.
  const refunding = refundsLanded(generation);
  if (refunding) {
    // The wait never fails by itself: only a Cancel or sign-out ends it, as that.
    await cancellable(refunding).catch((error: unknown) => {
      requireCurrent();
      throw error;
    });
    requireCurrent();
  }
  // The presign itself is not aborted on Cancel (the client's deadline still bounds it): Cancel
  // ends the send at once, and a presign the server committed still names its upload to refund.
  const request = api.presignAttachment(token, {
    content_type: pending.contentType,
    size_bytes: sizeBytes,
    filename: pending.fileName,
    // Only the composer's own paste is sent as one; a picked file is a document whatever its name.
    purpose: isPastedText(pending) ? "paste" : purpose,
  });
  const presign = await cancellable(request).catch((error: unknown) => {
    // Cancelled while the presign was out: a presign the server commits names an upload to
    // refund, and that refund is under way from now on, so a resend waits for it too.
    if (signal?.aborted) {
      trackRefund(generation, request.then((result) => refundUpload(token, result.attachment_id, generation)));
    }
    requireCurrent();
    throw presignFailure(error);
  });
  let unsettledPut: Promise<void> | null = null;
  try {
    requireCurrent();
    if (presign.api_upload) {
      const bytes = await cancellable(new File(pending.localUri).arrayBuffer());
      requireCurrent();
      if (bytes.byteLength !== sizeBytes) throw new AttachmentError("changed");
      await cancellable(uploadAttachmentBytes(token, presign, pending.contentType, bytes, signal));
    } else {
      // The system reads the file as it sends it: one that changed since the presign is refused first.
      if (localFileSize(pending.localUri) !== sizeBytes) throw new AttachmentError("changed");
      await uploadAttachmentFile(presign, pending.contentType, pending.localUri, {
        ...transfer,
        onAbandoned: (settled) => { unsettledPut = settled; },
      });
    }
    transfer.onProgress?.(1);
    requireCurrent();

    if (!presign.api_upload) {
      await confirmUpload(token, presign.attachment_id, requireCurrent, transfer.signal);
      requireCurrent();
    }

    try {
      const { invalidateGalleryCache } = await import("@/features/attachments/model/galleryListCache");
      invalidateGalleryCache();
    } catch {
      /* best-effort */
    }

    requireCurrent();
    return presign.attachment_id;
  } catch (error) {
    // A PUT that ignored Cancel or the stall may still land: the refund (which deletes the
    // object) waits for it, else it would write the object again after, with no row to own it.
    const put = unsettledPut as Promise<void> | null; // Set inside the PUT's callback.
    if (put) trackRefund(generation, put.then(() => refundUpload(token, presign.attachment_id, generation)));
    else startRefund(token, presign.attachment_id, generation);
    requireCurrent();
    throw error;
  }
}
