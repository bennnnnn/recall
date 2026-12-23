import { onAppStateChange } from "@/lib/foregroundRefresh";
import { beginOutage, noteBack } from "@/lib/network/outage";
import { createListenerSet } from "@/lib/listenerSet";

export { connectionLostAt } from "@/lib/network/outage";

/**
 * What the phone reads again once the API answers after an outage. A read that failed while
 * "No internet" or "Can't reach Recall" showed was read again only on the next return from the
 * background: the banner cleared over a stale or empty list. The connection check
 * (lib/network/useNetworkStatus.ts) now says when the API is back, and the list on screen, only that
 * one, decides whether it needs a fresh read. An open chat bypasses the ordinary stale window.
 *
 * The read waits a random 0–10 s: every phone the outage refused finds the API back within a
 * second or two of the others, and they must not all read again in the same second.
 */
const SPREAD_MS = 10_000;

/** The wait before the read, uniform over [0, 10 s). */
export function reconnectRefreshDelayMs(random: () => number = Math.random): number {
  return Math.floor(random() * SPREAD_MS);
}

const reconnected = createListenerSet();
const disconnected = createListenerSet();
/** The connection check passed after failing, with the app in the foreground. */
export function reportReconnected(): void {
  noteBack();
  reconnected.emit();
}

/** The connection check failed: a read waiting for the API is called off. */
export function reportDisconnected(): void {
  beginOutage();
  disconnected.emit();
}

/**
 * Runs `refresh` once after each reconnect, `delayMs()` later, if `onScreen()` holds both when
 * the API comes back and when the wait ends. The wait is called off when the connection drops
 * again, the app goes to the background, or the returned stop is called (the screen lost focus).
 */
export function onReconnect(
  refresh: () => void,
  onScreen: () => boolean = () => true,
  delayMs: () => number = reconnectRefreshDelayMs,
): () => void {
  let cancelWait: (() => void) | null = null;
  const cancel = () => {
    cancelWait?.();
    cancelWait = null;
  };
  const stopReconnected = reconnected.subscribe(() => {
    cancel();
    if (!onScreen()) return;
    const timer = setTimeout(() => {
      cancel();
      if (onScreen()) refresh();
    }, delayMs());
    const stopAppState = onAppStateChange((state) => {
      if (state === "background") cancel();
    });
    cancelWait = () => {
      clearTimeout(timer);
      stopAppState();
    };
  });
  const stopDisconnected = disconnected.subscribe(cancel);
  return () => {
    cancel();
    stopReconnected();
    stopDisconnected();
  };
}
