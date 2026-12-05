import type { ChatListSectionKey } from "@/features/chat/model/listSections";
import type { Chat } from "@/lib/api";

/** One row of the drawer's list: a section title, a chat, or the archived chats' Show more. */
export type DrawerChatListItem =
  | { type: "sectionHeader"; key: ChatListSectionKey; title: string }
  | { type: "row"; key: string; chat: Chat }
  | { type: "archivedMore"; key: "archived-more" };
