/** A one-shot read is still owed when the server asks it to wait. The
 * owning effect cancels the timer and any late completion together. */
export function schedulePageRead(
  read: (cancelled: () => boolean) => Promise<unknown>,
  delay?: number,
  settled?: () => void,
): () => void {
  let cancelled = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const run = async () => {
    const retry = await read(() => cancelled);
    if (cancelled) return;
    if (typeof retry === "number" && retry > 0) timer = setTimeout(run, retry);
    else settled?.();
  };
  if (delay === undefined) void run();
  else timer = setTimeout(run, delay);
  return () => {
    cancelled = true;
    clearTimeout(timer);
  };
}
