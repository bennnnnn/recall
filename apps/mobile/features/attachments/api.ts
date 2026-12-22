import { request, requestRaw } from "@/lib/api/client";
import { apiPath, withQuery } from "@/lib/api/path";
import type { AttachmentListResponse } from "@/features/attachments/types";
import { getSessionGeneration, requireTokenSession, SessionChangedError } from "@/lib/auth/session";
import { AttachmentError, UploadCancelledError } from "@/features/attachments/model/attachmentErrors";
import { isGone } from "@/lib/api/gone";
import { noteLibraryChanged } from "@/features/attachments/model/libraryChanges";

export { libraryChangedAt, noteLibraryChanged } from "@/features/attachments/model/libraryChanges";

async function deleteAttachment(token: string, attachmentId: string): Promise<void> {
  const generation = getSessionGeneration();
  await request<void>(apiPath`/attachments/${attachmentId}`, token, {
    method: "DELETE",
  });
  noteLibraryChanged();
  try {
    const { removeCachedAttachmentFiles } = await import("@/features/attachments/model/downloadChatAttachment");
    if (generation === getSessionGeneration()) await removeCachedAttachmentFiles(attachmentId);
  } catch {
    // Remote deletion already succeeded; a device cache failure must not undo it.
  }
}

/** A write that changes what Library holds, stamped once the server took it. */
function stampLibraryChange<T>(write: Promise<T>): Promise<T> {
  return write.then((result) => {
    noteLibraryChanged();
    return result;
  });
}

/**
 * What an upload is for. A chat file goes out with a message, so on a plan whose uploads
 * follow messages the server wants one left; a profile photo or a picture's reference
 * photo does not (apps/api modules/attachments/upload.py). A paste is a chat file holding
 * text pasted into the composer: the one upload the server reads as the user's own words,
 * so only the composer's paste sends it (attachments.ts uploadChatAttachment).
 */
export type UploadPurpose = "chat" | "paste" | "avatar" | "reference";

/** A file's indexing status, as the status read gives it. */
export type AttachmentIndexRow = {
  id: string;
  indexed?: boolean;
  state?: "ready" | "processing" | "partial" | "failed";
  pages_read?: number;
  total_pages?: number;
  created_at: string;
  original_filename?: string | null;
};

export const attachmentsApi = {
  presignAttachment: (
    token: string,
    body: { content_type: string; size_bytes: number; filename?: string; purpose?: UploadPurpose },
  ) =>
    stampLibraryChange(request<{
      attachment_id: string;
      upload_url: string;
      headers: Record<string, string>;
      api_upload: boolean;
    }>("/attachments/presign", token, {
      method: "POST",
      body: JSON.stringify(body),
    })),
  deleteAttachment,
  /** What the account keeps in Library and its plan's total (Settings → Storage). */
  getLibraryStorage: (token: string) =>
    request<{ used_bytes: number; limit_bytes: number }>("/attachments/storage", token),
  /** Composer cancel of an unlinked upload — same DELETE as Library delete. */
  cancelAttachment: deleteAttachment,
  confirmAttachment: (token: string, attachmentId: string, signal?: AbortSignal) =>
    stampLibraryChange(request<void>(apiPath`/attachments/${attachmentId}/confirm`, token, {
      signal,
      method: "POST",
    })),
  /**
   * Whether each file is indexed for chat, many in one request and with no download link
   * (`attachmentStatusBatch.ts`). A file the account no longer has is left out.
   */
  getAttachmentStatuses: (token: string, attachmentIds: readonly string[]) =>
    request<{ statuses: AttachmentIndexRow[] }>(withQuery("/attachments/status", { ids: attachmentIds }), token),
  listAttachments: (
    token: string,
    params: {
      category?: "images" | "files";
      q?: string;
      limit?: number;
      /** The `next_cursor` of the page before; omitted for the first page. */
      cursor?: string;
    } = {},
  ) => {
    const query = withQuery("/attachments", {
      category: params.category || undefined,
      q: params.q || undefined,
      limit: params.limit,
      cursor: params.cursor || undefined,
    });
    return request<AttachmentListResponse>(query, token);
  },
};

/** True if the Library row exists, false on 404, null if the probe itself failed. */
export async function attachmentRecordExists(
  token: string,
  attachmentId: string,
): Promise<boolean | null> {
  try {
    await request(apiPath`/attachments/${attachmentId}/url`, token);
    return true;
  } catch (error) {
    return isGone(error) ? false : null;
  }
}

/** A development API's own upload (local storage): the file is read and sent whole. */
const API_UPLOAD_TIMEOUT_MS = 120_000;

export type UploadTarget = {
  attachment_id: string;
  upload_url: string;
  api_upload: boolean;
  headers?: Record<string, string>;
};

/** How far the upload has got, and its Cancel (features/chat/model/sendUpload.ts). */
export type AttachmentTransfer = {
  signal?: AbortSignal;
  onProgress?: (fraction: number) => void;
  /** The wait ended (Cancel, a stall) while the system's own transfer had not: when it settles. */
  onAbandoned?: (settled: Promise<void>) => void;
};

/**
 * A development API's upload (`api_upload`, local storage) goes through the shared client
 * for its token refresh. Production's presigned storage upload never sees Recall's
 * credentials and is the system's own upload (`uploadAttachmentFile`, uploadTransfer.ts).
 */
export async function uploadAttachmentBytes(
  token: string,
  target: UploadTarget,
  contentType: string,
  bytes: ArrayBuffer,
  signal?: AbortSignal,
): Promise<void> {
  requireTokenSession(token);
  const generation = getSessionGeneration();
  const headers = { "Content-Type": contentType, ...target.headers };
  let response: Response;
  try {
    response = await requestRaw(apiPath`/attachments/${target.attachment_id}/upload`, token, {
      method: "PUT", headers, body: bytes, signal,
    }, true, API_UPLOAD_TIMEOUT_MS);
  } catch (error) {
    if (signal?.aborted) throw new UploadCancelledError();
    throw error;
  }
  if (generation !== getSessionGeneration()) throw new SessionChangedError();
  if (!response.ok) throw new AttachmentError("upload_failed");
}
