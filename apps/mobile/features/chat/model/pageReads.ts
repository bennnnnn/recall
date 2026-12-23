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

/** A page read starting now: its result, if it is the newest page, is noted as sent now. */
export function pageReadStarted(chatId: string): () => number {
  const [at, outage] = [Date.now(), outageNumber()];
  return () => {
    noteChatPageRead(chatId, at, outage);
    return at;
  };
}

/** The chat's newest page was read from the server at `at`.
 * `outage`: the outage the read was sent in; a page sent before a loss and landing after it
 * (even in the same millisecond) predates it. */
export function noteChatPageRead(chatId: string, at = Date.now(), outage = outageNumber()): void {
  setRecent(pageReads, chatId, { session: getSessionGeneration(), at, outage }, PAGE_READS_KEPT);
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
