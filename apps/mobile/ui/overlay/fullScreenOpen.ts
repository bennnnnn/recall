import { useEffect, useSyncExternalStore } from "react";

import { createValueStore } from "@/lib/listenerSet";

/**
 * How many open modals hide the screen. A full-screen page (the scanner, the plans page, a
 * full-screen diagram, the HTML preview, an attachment viewer) covers a chat that keeps its
 * focus, so the chat asks this to know nobody sees its thread: its figures hold still and a
 * memory warning lets its WebViews go (review of #3173). A count, as pages can stack.
 */
const openPages = createValueStore(0);

/** Counts this page as open while `visible`, and no longer once it hides or unmounts. */
export function useCountFullScreenOpen(visible: boolean): void {
  useEffect(() => {
    if (!visible) return;
    openPages.set(openPages.get() + 1);
    return () => openPages.set(openPages.get() - 1);
  }, [visible]);
}

/** The same, asked once, outside a render. */
export const isFullScreenOpen = (): boolean => openPages.get() > 0;

/** A full-screen page is open over whatever screen is in front. */
export function useFullScreenOpen(): boolean {
  return useSyncExternalStore(openPages.subscribe, () => openPages.get() > 0);
}

/** Tests: no page open, no listeners. */
export function resetFullScreenOpenForTest(): void {
  openPages.reset();
}
