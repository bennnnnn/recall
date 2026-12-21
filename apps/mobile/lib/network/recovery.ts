import { createListenerSet, createValueStore } from "@/lib/listenerSet";

// A foreground read and a link event can share the same clock tick.
let outage = 0;
export function beginOutage(): void { outage++; }
export function outageNumber(): number { return outage; }

const demand = new Map<object, number>();
export const recoveryInterval = createValueStore(60_000);
export const recoveryResumed = createListenerSet();
export const recoveryPaused = createValueStore(false);

/** The shortest foreground interval wins until its screen or operation releases it. */
export function prioritizeRecovery(maxMs: number): () => void {
  const owner = {};
  demand.set(owner, maxMs);
  const update = () => recoveryInterval.set(Math.min(60_000, ...demand.values()));
  update();
  return () => {
    demand.delete(owner);
    update();
  };
}

/** Pause offline. A return can skip our backoff, but never a server's Retry-After. */
export function waitForRecovery(ms: number, signal: AbortSignal, minimum = 0): Promise<void> {
  return new Promise((resolve) => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const earliest = Date.now() + minimum;
    const finish = () => {
      clearTimeout(timer);
      unsubscribe();
      stopResume();
      signal.removeEventListener("abort", finish);
      resolve();
    };
    const schedule = (delay: number) => {
      clearTimeout(timer);
      if (!recoveryPaused.get()) timer = setTimeout(finish, Math.max(delay, earliest - Date.now()));
    };
    const unsubscribe = recoveryPaused.subscribe(() => schedule(0));
    const stopResume = recoveryResumed.subscribe(() => schedule(0));
    signal.addEventListener("abort", finish, { once: true });
    if (signal.aborted) finish();
    else schedule(ms);
  });
}
