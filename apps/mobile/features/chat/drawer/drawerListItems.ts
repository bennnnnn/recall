import { ARCHIVED_CHAT_SECTION, PINNED_CHAT_SECTION, type ChatListSectionKey } from "@/features/chat/model/listSections";
import type { Chat } from "@/lib/api";

/**
 * One row of the drawer's list: a section title, a chat, the archived chats' Show more, or the
 * dated chats' end while pages remain.
 */
export type DrawerChatListItem =
  /** `first`: the list's first group, which the nav's own line already sets off. */
  | { type: "sectionHeader"; key: ChatListSectionKey; title: string; first: boolean }
  | { type: "row"; key: string; chat: Chat; section: ChatListSectionKey }
  | { type: "archivedMore"; key: "archived-more" }
  | { type: "olderMore"; key: "older-more"; cursor: string };

/**
 * Where the drawer's list is scrolled to, as far as a re-read's cut cares: the last dated chat
 * on screen, and whether its end is (the archived chats, their Show more, or the dated chats'
 * end row): cutting there would move the rows the user is reading.
 */
export type DrawerListView = { lastDated: string | null; atEnd: boolean };

/** The view the list's on-screen items (in order) make. */
export function drawerListView(shown: readonly DrawerChatListItem[]): DrawerListView {
  let lastDated: string | null = null;
  let atEnd = false;
  for (const item of shown) {
    if (item.type === "olderMore" || item.type === "archivedMore") atEnd = true;
    else if (item.type === "row" && item.section === ARCHIVED_CHAT_SECTION) atEnd = true;
    else if (item.type === "row" && item.section !== PINNED_CHAT_SECTION) lastDated = item.chat.id;
  }
  return { lastDated, atEnd };
}
