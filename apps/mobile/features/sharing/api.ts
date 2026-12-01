import { request } from "@/lib/api/client";
import { confirmedDelete } from "@/lib/api/confirmedDelete";
import { apiPath } from "@/lib/api/path";
import type { ShareLink, SharedChat } from "@/features/sharing/types";

export const sharingApi = {
  /** A public link to the chat as it is now; later messages are not in it. */
  createShareLink: (token: string, chatId: string) =>
    request<ShareLink>(apiPath`/chats/${chatId}/share`, token, { method: "POST" }),
  /** The user's links, newest first. */
  listShareLinks: async (token: string) =>
    (await request<{ shares: ShareLink[] }>("/chats/shares", token)).shares,
  deleteShareLink: (token: string, shareId: string) =>
    request<void>(apiPath`/chats/shares/${shareId}`, token, { method: "DELETE" }),
  /** Called only after the user confirmed it, and says so (`confirmedDelete`). */
  deleteAllShareLinks: (token: string) => request<void>("/chats/shares", token, confirmedDelete()),
  /** A link's copy of a chat: anyone holding the link may read it, signed in or not. */
  getSharedChat: (token: string | null, shareId: string) =>
    request<SharedChat>(apiPath`/shares/${shareId}`, token),
};
