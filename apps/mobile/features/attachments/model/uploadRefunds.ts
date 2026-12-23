/**
 * Refunds of uploads that never reached a message (cancelled or failed). The server counts a
 * pending upload's bytes against the Library until its refund lands, so a resend of the same
 * sign-in waits for the refunds under way: each holds sends for at most `REFUND_WAIT_MAX_MS`
 * from when it began, however many sends come after it (review of #3190).
 */
/** How long a refund holds sends from when it began: one stuck no longer holds any. */
const REFUND_WAIT_MAX_MS = 10_000;

type Refund = { generation: number; holdsUntil: number; done: Promise<void> };
/** Refunds still under way, each with its sign-in. */
const refunds = new Set<Refund>();

/**
 * Keep `work` (a refund, or what must settle before one and then the refund) as under way until
 * it settles. A presign that failed committed nothing to refund: settled is all a resend waits for.
 */
export function trackRefund(generation: number, work: Promise<unknown>): void {
  const refund: Refund = {
    generation,
    holdsUntil: Date.now() + REFUND_WAIT_MAX_MS,
    done: Promise.allSettled([work]).then(() => { refunds.delete(refund); }),
  };
  refunds.add(refund);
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
