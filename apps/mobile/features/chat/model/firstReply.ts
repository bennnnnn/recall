import type { Message } from "@/lib/api";

/** The reply's own chat and title source, independent of the route now on screen. */
export type FirstReplyContext = {
  chatId: string | null;
  titleOnStream: boolean;
  /** The server is naming the chat from this reply: wait even past a placeholder title. */
  titleDue?: boolean;
  firstUserText?: string;
};

/** Words or an attachment marker for the chat's provisional drawer row. */
export function firstUserText(messages: readonly Message[]): string | undefined {
  const user = messages.find((m) => m.role === "user");
  if (!user) return undefined;
  if (user.content?.trim()) return user.content;
  if (user.local_image_uri) return "[Image: local]";
  if (user.local_file_name || user.local_file_uri) {
    return `[File: ${user.local_file_name ?? "file"}]`;
  }
  return user.content;
}
