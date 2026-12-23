import type { ConnectivityStatus } from "@/lib/network/probe";
import { retryDelayMs } from "@/lib/network/retryDelay";

/**
 * Checks of a connection that is down, one loop for the app's status (`useNetworkStatus`) and a
 * failed launch (`AuthLoadingShell`; review of #3197).
 */
type OutageChecks = {
  /** Checks at once, the waits started over (a new link, a return). Asked while a check is on its
   * way, it checks again once that one answers: its answer may be the old link's. */
  now(): void;
  /** Checks after the next wait. */
  later(): void;
  /** No check while the app is in the background; an answer on its way is still heard. */
  pause(): void;
  /** Back on screen: a loop still checking checks at once, the waits started over. */
  resume(): void;
  /** Nothing more: no check, and an answer on its way is not heard. */
  stop(): void;
};

/**
 * `check` again after each wait, longer each time (`retryDelayMs`: a fixed loop sent phones to
 * /health in step), while `found` says to go on. `found` hears every answer (`again`: a new link
 * came while it looked); once it says to stop, the loop is over and nothing starts it again.
 */
export function outageChecks(
  check: () => Promise<ConnectivityStatus>,
  found: (status: ConnectivityStatus, again: boolean) => boolean,
  { paused = false }: { paused?: boolean } = {},
): OutageChecks {
  let attempt = 0;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let looking = false;
  let again = false;
  let over = false;
  const clear = () => {
    if (timer) clearTimeout(timer);
    timer = null;
  };
  const look = () => {
    clear();
    looking = true;
    again = false;
    void check().then((status) => {
      looking = false;
      if (over) return;
      if (!found(status, again)) {
        over = true;
        return;
      }
      if (paused) return;
      if (again) {
        attempt = 0;
        look();
      } else later();
    });
  };
  const later = () => {
    if (over || paused) return;
    clear();
    timer = setTimeout(look, retryDelayMs(attempt++));
  };
  return {
    now() {
      if (over) return;
      attempt = 0;
      if (looking) again = true;
      else if (!paused) look();
    },
    later,
    pause() {
      paused = true;
      clear();
    },
    resume() {
      paused = false;
      attempt = 0;
      if (over) return;
      if (looking) again = true;
      else look();
    },
    stop() {
      over = true;
      clear();
    },
  };
}
