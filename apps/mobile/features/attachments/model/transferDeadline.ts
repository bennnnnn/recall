import { abortError, serverUnreachableError, untilAborted } from "@/lib/api/deadline";

/** A native operation can ignore abort. End the caller's wait independently, and
 * extend it only when the high-water mark advances. A wait ended before the operation is told
 * through `abandoned`, with when the operation settles: cleanup that would race it (an upload's
 * refund deleting the object a late PUT then writes) waits for that. */
export async function withTransferDeadline<T>(
  caller: AbortSignal | undefined,
  run: (signal: AbortSignal, advance: (bytes: number) => boolean) => Promise<T>,
  stallMs = 30_000,
  timeoutError: () => Error = serverUnreachableError,
  abandoned?: (settled: Promise<void>) => void,
): Promise<T> {
  if (caller?.aborted) throw abortError();
  const stop = new AbortController();
  const cancel = () => stop.abort();
  let stalled = false;
  let sent = 0;
  let finished = false;
  let timer: ReturnType<typeof setTimeout>;
  const arm = () => setTimeout(() => {
    stalled = true;
    stop.abort();
  }, stallMs);
  const advance = (bytes: number) => {
    if (finished || stop.signal.aborted || !Number.isFinite(bytes) || bytes <= sent) return false;
    sent = bytes;
    clearTimeout(timer);
    timer = arm();
    return true;
  };
  caller?.addEventListener("abort", cancel, { once: true });
  timer = arm();
  const operation = run(stop.signal, advance);
  let settled = false;
  const done = operation.then(() => { settled = true; }, () => { settled = true; });
  try {
    return await untilAborted(operation, stop.signal);
  } catch (error) {
    if (!settled) abandoned?.(done);
    throw stalled ? timeoutError() : error;
  } finally {
    finished = true;
    clearTimeout(timer);
    caller?.removeEventListener("abort", cancel);
  }
}
