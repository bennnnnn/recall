import type { ChatListSectionKey } from "@/features/chat/model/listSections";
import type { Chat } from "@/lib/api";

/**
 * One row of the drawer's list: a section title, a chat, the archived chats' Show more, or the
 * dated chats' end while pages remain.
 */
export type DrawerChatListItem =
  /** `first`: the list's first group, which the nav's own line already sets off. */
  | { type: "sectionHeader"; key: ChatListSectionKey; title: string; first: boolean }
  | { type: "row"; key: string; chat: Chat }
  | { type: "archivedMore"; key: "archived-more" }
  | { type: "olderMore"; key: "older-more"; cursor: string };
