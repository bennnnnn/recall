import { getSessionGeneration } from "@/lib/auth/session";
import { readStamp, sentSinceLost, type ReadStamp } from "@/lib/network/outage";
import { setRecent } from "@/lib/cache/recentEntries";

/**
 * When this sign-in last had each chat's newest page from the server, by any path: the chat's
 * open, a silent refetch (a return, the API back), the page a dropped turn's reply settled with
 * (useDroppedTurnReconcile), or the page kept for it. The view's own record missed the reply's
 * page: read as the API came back, it was read again once the check saw the API back (a 304).
 */
const pageReads = new Map<string, { session: number; stamp: ReadStamp }>();

/**
 * The chats whose read is kept. Opening a chat never asks this (it goes through the kept page):
 * a chat past them costs one silent refetch on a return or reconnect, only when its kept page is
 * gone too (a 304 when unchanged).
 */
export const PAGE_READS_KEPT = 200;

/**
 * The chat's newest page came from the server, by a read `stamp`ed as it was sent: a page sent
 * before a loss and landing after it predates the loss (lib/network/outage.ts).
 */
export function noteChatPageRead(chatId: string, stamp: ReadStamp): void {
  setRecent(pageReads, chatId, { session: getSessionGeneration(), stamp }, PAGE_READS_KEPT);
}

/** A page read sent now: the returned note records it, once it is the newest page. */
export function pageReadStarted(chatId: string): () => void {
  const stamp = readStamp();
  return () => noteChatPageRead(chatId, stamp);
}

/** Sign-out (with the cached threads, `clearAllCachedChatMessages`): the session fence
 * already hides these from the next sign-in; this lets the map go. */
export function clearChatPageReads(): void {
  pageReads.clear();
}

/** When this sign-in last read the chat's newest page, if it did. */
export function chatPageReadAt(chatId: string): number | undefined {
  const read = pageReads.get(chatId);
  return read?.session === getSessionGeneration() ? read.stamp.at : undefined;
}

/** This sign-in read the chat's newest page by a read sent since the connection was last lost. */
export function pageReadAfterLoss(chatId: string): boolean {
  const read = pageReads.get(chatId);
  return !!read && read.session === getSessionGeneration() && sentSinceLost(read.stamp);
}
