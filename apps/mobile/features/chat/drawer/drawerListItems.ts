import type { TFunction } from "i18next";

import { dateGroups, type DateGroup } from "@/features/chat/drawer/dateHeadings";
import { ARCHIVED_CHAT_SECTION, PINNED_CHAT_SECTION, type ChatListSectionKey } from "@/features/chat/model/listSections";
import type { Chat, ChatList } from "@/lib/api";

/**
 * One row of the drawer's list: a section title, a chat, the archived chats' Show more, or the
 * dated chats' end while pages remain.
 */
export type DrawerChatListItem =
  /** `first`: the list's first group, which the nav's own line already sets off. */
  | { type: "sectionHeader"; key: string; title: string; first: boolean; opensOn?: Date }
  | { type: "row"; key: string; chat: Chat; section: ChatListSectionKey }
  | { type: "archivedMore"; key: "archived-more" }
  | { type: "olderMore"; key: "older-more"; cursor: string };

/** The list's rows: each group's heading and its chats. `moreArchived`: Archived has a Show more. */
export function drawerListItems(
  groups: ChatList,
  { t, now, moreArchived }: { t: TFunction; now: Date; moreArchived: boolean },
): DrawerChatListItem[] {
  const items: DrawerChatListItem[] = [];
  const own = (section: ChatListSectionKey, title: string, chats: Chat[]): DateGroup =>
    ({ key: section, title, chats: chats.map((chat) => ({ chat, section })) });
  // Archived waits until every dated page is read: the next page joins the dated sections,
  // so the list's end must be theirs, or it would load out of sight above the archived rows.
  const archived = groups.next_cursor ? [] : groups.archived;
  const sections = [
    own(PINNED_CHAT_SECTION, t("drawer.pinned"), groups.pinned),
    ...dateGroups(groups, t, now),
    own(ARCHIVED_CHAT_SECTION, t("drawer.archived"), archived),
  ];
  for (const { key, title, chats, opensOn } of sections) {
    if (chats.length === 0) continue;
    items.push({ type: "sectionHeader", key, title, first: items.length === 0, opensOn });
    for (const { chat, section } of chats) items.push({ type: "row", key: chat.id, chat, section });
    if (key === ARCHIVED_CHAT_SECTION && moreArchived) items.push({ type: "archivedMore", key: "archived-more" });
  }
  // While a page remains the list has not ended (nor is it empty): its end row reads the next.
  if (groups.next_cursor) items.push({ type: "olderMore", key: "older-more", cursor: groups.next_cursor });
  return items;
}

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
