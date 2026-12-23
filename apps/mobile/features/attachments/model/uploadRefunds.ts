/**
 * Refunds of uploads that never reached a message (cancelled or failed). The server counts a
 * pending upload's bytes against the Library until its refund lands, so a resend of the same
 * sign-in waits for the refunds under way: each holds sends for at most `REFUND_WAIT_MAX_MS`
 * from when it began, however many sends come after it (review of #3190).
 */
import { api } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { getSessionGeneration } from "@/lib/auth/session";
import { sleep } from "@/lib/scheduleTimeout";

/** A refund's one retry waits at most this, whatever Retry-After the server names. */
const REFUND_RETRY_MAX_MS = 5000;
/** How long a refund holds sends from when it began: one stuck no longer holds any. */
const REFUND_WAIT_MAX_MS = 10_000;

type Refund = { generation: number; holdsUntil: number; done: Promise<void> };
/** Refunds still under way, each with its sign-in. */
const refunds = new Set<Refund>();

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
 * Keep `work` (a refund, or what must settle before one and then the refund) as under way until
 * it settles. A presign that failed committed nothing to refund: settled is all a resend waits for.
 */
function trackRefund(generation: number, work: Promise<unknown>): void {
  const refund: Refund = {
    generation,
    holdsUntil: Date.now() + REFUND_WAIT_MAX_MS,
    done: Promise.allSettled([work]).then(() => { refunds.delete(refund); }),
  };
  refunds.add(refund);
}

/**
 * Refund upload `id` now, or once `after` settles: a presign still out names its upload only
 * when it answers, and a PUT that ignored Cancel must land before the refund deletes its object.
 */
export function startRefund(token: string, generation: number, id: string | Promise<string>, after?: Promise<unknown>): void {
  const settled = after ? Promise.allSettled([after]) : Promise.resolve();
  trackRefund(generation, settled.then(() => id).then((uploadId) => refundUpload(token, uploadId, generation)));
}

/**
 * This sign-in's refunds under way, as one wait that ends when they land or when the last of them
 * stops holding sends. Null when none holds any.
 */
export function refundsLanded(generation: number): Promise<void> | null {
  const now = Date.now();
  const mine = [...refunds].filter((refund) => refund.generation === generation && refund.holdsUntil > now);
  if (!mine.length) return null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const until = Math.max(...mine.map((refund) => refund.holdsUntil)) - now;
  const capped = new Promise<void>((resolve) => { timer = setTimeout(resolve, until); });
  return Promise.race([Promise.all(mine.map((refund) => refund.done)).then(() => undefined), capped])
    .finally(() => clearTimeout(timer));
}
