import { trackRefund } from "@/features/attachments/model/uploadRefunds";
import { api } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { getSessionGeneration } from "@/lib/auth/session";
import { sleep } from "@/lib/scheduleTimeout";

/** A refund's one retry waits at most this, whatever Retry-After the server names. */
const REFUND_RETRY_MAX_MS = 5000;
/** Refund an unlinked upload outside the send path, scoped to the original account. */
export async function refundUpload(token: string, id: string, generation: number): Promise<void> {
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
 * Refund upload `id` now, or once `after` settles: a presign still out names its upload only
 * when it answers, and a PUT that ignored Cancel must land before the refund deletes its object.
 */
export function startRefund(token: string, generation: number, id: string | Promise<string>, after?: Promise<unknown>): void {
  const settled = after ? Promise.allSettled([after]) : Promise.resolve();
  trackRefund(generation, settled.then(() => id).then((uploadId) => refundUpload(token, uploadId, generation)));
}
