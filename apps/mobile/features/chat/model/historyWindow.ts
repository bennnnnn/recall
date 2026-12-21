import type { Message } from "@/lib/api";
import { isServerId } from "@/lib/serverId";
import { MESSAGE_PAGE_SIZE } from "@/features/chat/model/constants";

/** Every row is one the server holds: a saved row, or a sent message its saved reply confirms. */
export function isSettledThread(messages: Message[]): boolean {
  return messages.length > 0 && messages.every((message, index) => {
    if (isServerId(message.id)) return true;
    const next = messages[index + 1];
    return message.role === "user" && next?.role === "assistant" && isServerId(next.id);
  });
}

export const WINDOW_SIZE = 8 * MESSAGE_PAGE_SIZE;

/** Drop only reloadable rows at the edge opposite the reader. The retained
 * edge must be a server cursor even when a local question has a saved reply. */
export function boundedWindow(rows: Message[], older: boolean): Message[] {
  if (rows.length <= WINDOW_SIZE || !isSettledThread(rows)) return rows;
  if (older) {
    const end = isServerId(rows[WINDOW_SIZE - 1].id) ? WINDOW_SIZE : WINDOW_SIZE - 1;
    return rows.slice(0, end);
  }
  const start = rows.length - WINDOW_SIZE;
  return rows.slice(isServerId(rows[start].id) ? start : start + 1);
}
