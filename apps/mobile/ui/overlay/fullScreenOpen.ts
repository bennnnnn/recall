import { useEffect, useSyncExternalStore } from "react";

import { createValueStore } from "@/lib/listenerSet";

/**
 * How many open modals hide the screen. A full-screen page (the scanner, the plans page, a
 * full-screen diagram, the HTML preview, an attachment viewer) covers a chat that keeps its
 * focus, so the chat asks this to know nobody sees its thread: its figures hold still and a
 * memory warning lets its WebViews go (review of #3173). A count, as pages can stack.
 */
const openPages = createValueStore(0);

/** How many pages that welcome a new account (the first tour) are open. */
const welcomePages = createValueStore(0);

/** Counts this page as open while `visible`, and no longer once it hides or unmounts. */
export const useCountFullScreenOpen = (visible: boolean): void => useCountOpen(openPages, visible);

/** Counts a page that welcomes a new account, beside its count as a full-screen page. */
export const useCountWelcomePage = (visible: boolean): void => useCountOpen(welcomePages, visible);

/** Whether one is open, asked once: the plans are not offered over it. */
export const isWelcomePageOpen = (): boolean => welcomePages.get() > 0;

function useCountOpen(pages: typeof openPages, visible: boolean): void {
  useEffect(() => {
    if (!visible) return;
    pages.set(pages.get() + 1);
    return () => pages.set(pages.get() - 1);
  }, [pages, visible]);
}

/** A full-screen page is open over whatever screen is in front. */
export function useFullScreenOpen(): boolean {
  return useSyncExternalStore(openPages.subscribe, () => openPages.get() > 0);
}

/** Tests: no page open, no listeners. */
export function resetFullScreenOpenForTest(): void {
  openPages.reset();
  welcomePages.reset();
}
