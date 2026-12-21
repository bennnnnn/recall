import { abortError, serverUnreachableError, untilAborted } from "@/lib/api/deadline";

/** A native operation can ignore abort. End the caller's wait independently, and
 * extend it only when the high-water mark advances. */
export async function withTransferDeadline<T>(
  caller: AbortSignal | undefined,
  run: (signal: AbortSignal, advance: (bytes: number) => boolean) => Promise<T>,
  stallMs = 30_000,
  timeoutError: () => Error = serverUnreachableError,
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
  try {
    return await untilAborted(run(stop.signal, advance), stop.signal);
  } catch (error) {
    throw stalled ? timeoutError() : error;
  } finally {
    finished = true;
    clearTimeout(timer);
    caller?.removeEventListener("abort", cancel);
  }
}
