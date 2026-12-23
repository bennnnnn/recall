import { untilAborted } from "@/lib/api/deadline";
import { api } from "@/lib/api";
import { isUploadStillVerifying, UploadCancelledError } from "@/features/attachments/model/attachmentErrors";

/** How many times a confirm is asked while the server is still checking the upload. */
export const CONFIRM_TRIES = 4;
/** The wait when the server names none; it asks for 2 s (`Retry-After`). */
const DEFAULT_WAIT_MS = 2_000;
/** The longest wait between tries: a sign-out is noticed only once a wait ends. */
const MAX_WAIT_MS = 10_000;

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
 * server's wait (at most `MAX_WAIT_MS`), up to `CONFIRM_TRIES` times, before the upload is
 * given up (cancelled and refunded by the caller). Cancel ends a wait at once; a sign-out
 * ends the upload when the wait is over (`requireCurrent`).
 */
export async function confirmUpload(
  token: string,
  attachmentId: string,
  requireCurrent: () => void,
  signal?: AbortSignal,
): Promise<void> {
  for (let attempt = 1; ; attempt++) {
    try {
      requireCurrent();
      const request = api.confirmAttachment(token, attachmentId, signal);
      await (signal ? untilAborted(request, signal) : request);
      return;
    } catch (error) {
      // Cancel tapped while a try was on its way: the upload was cancelled, whatever it answered.
      if (signal?.aborted) throw new UploadCancelledError();
      if (!isUploadStillVerifying(error) || attempt >= CONFIRM_TRIES) throw error;
      // The next try checks the sign-in first.
      await pause(Math.min(error.retryAfterMs ?? DEFAULT_WAIT_MS, MAX_WAIT_MS), signal);
    }
  }
}
