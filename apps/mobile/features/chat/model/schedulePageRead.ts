/** A one-shot read is still owed when the server asks it to wait. The owning effect's cleanup
 * cancels the timer, any late completion and the request itself (its signal) together. */
export function schedulePageRead(
  read: (cancelled: () => boolean, signal: AbortSignal) => Promise<unknown>,
  delay?: number,
  settled?: () => void,
): () => void {
  const owner = new AbortController();
  const cancelled = () => owner.signal.aborted;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const run = async () => {
    const retry = await read(cancelled, owner.signal);
    if (cancelled()) return;
    if (typeof retry === "number" && retry > 0) timer = setTimeout(run, retry);
    else settled?.();
  };
  if (delay === undefined) void run();
  else timer = setTimeout(run, delay);
  return () => {
    owner.abort();
    clearTimeout(timer);
  };
}
