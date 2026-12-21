import { outageNumber } from "@/lib/network/recovery";
import { getSessionGeneration } from "@/lib/auth/session";
import { setRecent } from "@/lib/cache/recentEntries";

/**
 * When this sign-in last had each chat's newest page from the server, by any path: the chat's
 * open, a silent refetch (a return, the API back), the page a dropped turn's reply settled with
 * (useDroppedTurnReconcile), or the page kept for it. The view's own record missed the reply's
 * page: read as the API came back, it was read again once the check saw the API back (a 304).
 */
const pageReads = new Map<string, { session: number; at: number; outage: number }>();

/**
 * The chats whose read is kept. Opening a chat never asks this (it goes through the kept page):
 * a chat past them costs one silent refetch on a return or reconnect, only when its kept page is
 * gone too (a 304 when unchanged).
 */
export const PAGE_READS_KEPT = 200;

/** The chat's newest page landed from the server `at` (now). */
export function noteChatPageRead(chatId: string, at = Date.now()): void {
  setRecent(pageReads, chatId, { session: getSessionGeneration(), at, outage: outageNumber() }, PAGE_READS_KEPT);
}

/** Sign-out (with the cached threads, `clearAllCachedChatMessages`): the session fence
 * already hides these from the next sign-in; this lets the map go. */
export function clearChatPageReads(): void {
  pageReads.clear();
}

/** When this sign-in last read the chat's newest page, if it did. */
export function chatPageReadAt(chatId: string): number | undefined {
  const read = pageReads.get(chatId);
  return read?.session === getSessionGeneration() ? read.at : undefined;
}

/** The page must have landed in this outage or later, even on a same-millisecond return. */
export function pageReadAfterLoss(chatId: string, lostAt: number): boolean {
  const read = pageReads.get(chatId);
  return !!read && read.session === getSessionGeneration() && read.at >= lostAt && read.outage === outageNumber();
}
