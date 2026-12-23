import { getSessionGeneration } from "@/lib/auth/session";
import { connectionLostAt, readStamp, sentSinceLost, type ReadStamp } from "@/lib/network/outage";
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
 * before a loss and landing after it predates the loss (lib/network/outage.ts). A read sent
 * earlier than the one noted, landing after it, leaves the later one noted (review of #3190).
 */
export function noteChatPageRead(chatId: string, stamp: ReadStamp): void {
  const session = getSessionGeneration();
  const noted = pageReads.get(chatId);
  if (noted?.session === session && sentLater(noted.stamp, stamp)) return;
  setRecent(pageReads, chatId, { session, stamp }, PAGE_READS_KEPT);
}

/** `a` was sent after `b`: in a later outage, or later in the same one. */
function sentLater(a: ReadStamp, b: ReadStamp): boolean {
  return a.outage !== b.outage ? a.outage > b.outage : a.at > b.at;
}

/** A page read sent now: the returned note records it, once it is the newest page, and gives
 * its stamp (the time its kept copy is as of). */
export function pageReadStarted(chatId: string): () => ReadStamp {
  const stamp = readStamp();
  return () => {
    noteChatPageRead(chatId, stamp);
    return stamp;
  };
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

/**
 * No outage made the chat's page stale: none began in this run, or a read sent since the last
 * loss brought it. Every freshness gate (a silent read's skip, a kept page shown on reopen) asks
 * this first: within the stale window or not, a page from before a loss is not current.
 */
export function pageOutlivedLoss(chatId: string): boolean {
  return connectionLostAt() === 0 || pageReadAfterLoss(chatId);
}
