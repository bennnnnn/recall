import type { Chat, ChatList } from "@/lib/api";
import { emptyChatList, insertNewChatsByRecency, type PageTrim } from "@/features/chat/model/listSections";
import type { DrawerListView } from "@/features/chat/drawer/drawerListItems";
import { FOREGROUND_STALE_MS } from "@/lib/cache/freshness";

/** How long a GET /chats response stays fresh for drawer paint / prefetch. */
export const CHAT_LIST_STALE_MS = FOREGROUND_STALE_MS.chatList;

/** "full" shows the spinner; "revalidate" reads behind the rows shown, when a chat changed since. */
type DrawerChatFetchMode = "skip" | "full" | "revalidate";

/**
 * Opening the sidebar paints from cache after the first load, and reads the list again
 * behind it only when this phone changed a chat since (useDrawerChatList). A chat started on
 * another device shows on the return to this one (a read once the list is older than
 * `CHAT_LIST_STALE_MS`), a pull-to-refresh or a relaunch. Closed-drawer idle warm lives in
 * useDrawerChatList.
 */
export function drawerChatFetchMode(opts: {
  isDrawerOpen: boolean;
  hasToken: boolean;
  hasLoadedOnce: boolean;
}): DrawerChatFetchMode {
  if (!opts.isDrawerOpen || !opts.hasToken) return "skip";
  if (opts.hasLoadedOnce) return "revalidate";
  return "full";
}

/** Closed-drawer idle warm is for first paint, not for closing the sidebar. */
export function shouldWarmClosedDrawerChatList(opts: {
  hasToken: boolean;
  isDrawerOpen: boolean;
  hasLoadedOnce: boolean;
}): boolean {
  return opts.hasToken && !opts.isDrawerOpen && !opts.hasLoadedOnce;
}

/** Insert a chat into drawer groups if it is not already listed. */
export function insertChatIntoGroups(groups: ChatList, chat: Chat): ChatList {
  return insertNewChatsByRecency(groups, [chat]);
}

/**
 * How a re-read landing now may cut the list's older pages: not at all while the drawer is open
 * or its list shows the end (the cut would move the rows on screen), else below the last dated
 * chat it shows. The list stays mounted when the drawer closes, scroll and all.
 */
export function drawerPageTrim(open: boolean, view: DrawerListView): PageTrim | null {
  return open || view.atEnd ? null : { keepThrough: view.lastDated };
}

export { emptyChatList };
