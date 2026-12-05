import { api } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { UploadCancelledError } from "@/features/attachments/model/attachmentErrors";

/** How many times a confirm is asked while the server is still checking the upload. */
export const CONFIRM_TRIES = 4;
/** The wait when the server names none; it asks for 2 s (`Retry-After`). */
const DEFAULT_WAIT_MS = 2_000;

/** Another request is still checking this upload (apps/api modules/attachments/workflow.py). */
function stillVerifying(error: unknown): error is ApiRequestError {
  return error instanceof ApiRequestError && error.status === 409 && error.code === "upload_verifying";
}

/** Resolves after `ms`, or rejects with Cancel at once when `signal` aborts. */
function pause(ms: number, signal: AbortSignal | undefined): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new UploadCancelledError());
      return;
    }
    const onAbort = () => {
      clearTimeout(timer);
      reject(new UploadCancelledError());
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

/**
 * Confirm a file put in storage. While another request is still checking it (409
 * `upload_verifying`, `Retry-After: 2`) the file is fine: the confirm is asked again after the
 * server's wait, up to `CONFIRM_TRIES` times, before the upload is given up (cancelled and
 * refunded by the caller). Cancel and a sign-out stop the wait (`requireCurrent`).
 */
export async function confirmUpload(
  token: string,
  attachmentId: string,
  requireCurrent: () => void,
  signal?: AbortSignal,
): Promise<void> {
  for (let attempt = 1; ; attempt++) {
    try {
      await api.confirmAttachment(token, attachmentId);
      return;
    } catch (error) {
      if (!stillVerifying(error) || attempt >= CONFIRM_TRIES) throw error;
      await pause(error.retryAfterMs ?? DEFAULT_WAIT_MS, signal);
      requireCurrent();
    }
  }
}
