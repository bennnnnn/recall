import { AppState, type AppStateStatus } from "react-native";

import { onAppStateChange } from "@/lib/foregroundRefresh";

/**
 * Shared once-per-second tick broadcaster.
 *
 * `CircularClockBlock` fences render inside a FlashList, which over-renders a
 * bit beyond the visible viewport (`drawDistance`). Before this module, each
 * mounted clock ran its own `setInterval`, so N clocks off-screen meant N
 * independent timers ticking forever until FlashList unmounted the row. This
 * module runs exactly one interval — reference-counted so it starts on the
 * first subscriber and stops once the last one unsubscribes — and fans the
 * tick out to every subscriber. Same house pattern as
 * `features/chat/model/streamingDraftStore.ts`: module-level state + a `Set<Listener>` +
 * subscribe/publish.
 *
 * Nobody sees a clock while the app is in the background, so the interval stops then; on
 * return every clock ticks at once, showing the right time before the next second. iOS's
 * `inactive` (Control Centre, a system prompt, Face ID) leaves the app on screen: it ticks on.
 */

type ClockTickListener = () => void;

const TICK_INTERVAL_MS = 1000;

const listeners = new Set<ClockTickListener>();
let intervalId: ReturnType<typeof setInterval> | null = null;
let stopFollowingApp: (() => void) | null = null;

function broadcastTick(): void {
  listeners.forEach((listener) => listener());
}

/** Anything but the background counts as on screen: "unknown" (before the first report) too. */
function appOnScreen(state: string | null | undefined): boolean {
  return state !== "background";
}

function startInterval(): void {
  if (intervalId != null) return;
  intervalId = setInterval(broadcastTick, TICK_INTERVAL_MS);
}

function stopInterval(): void {
  if (intervalId == null) return;
  clearInterval(intervalId);
  intervalId = null;
}

function followAppState(state: AppStateStatus): void {
  if (!appOnScreen(state)) {
    stopInterval();
    return;
  }
  if (intervalId != null) return;
  broadcastTick();
  startInterval();
}

/**
 * Subscribe to the shared once-per-second tick. The underlying interval is
 * created lazily on the first subscriber and cleared once the last
 * subscriber unsubscribes — call the returned function on unmount.
 */
export function subscribeClockTick(listener: ClockTickListener): () => void {
  listeners.add(listener);
  if (!stopFollowingApp) {
    stopFollowingApp = onAppStateChange(followAppState);
    if (appOnScreen(AppState.currentState)) startInterval();
  }

  return () => {
    listeners.delete(listener);
    if (listeners.size > 0) return;
    stopInterval();
    stopFollowingApp?.();
    stopFollowingApp = null;
  };
}
