import type { Message } from "@/lib/api";
import { isServerId } from "@/lib/serverId";
import { MESSAGE_PAGE_SIZE } from "@/features/chat/model/constants";

/** A row the server holds: a saved row, or a sent message its saved reply confirms. */
function isSettledRow(messages: Message[], index: number): boolean {
  const message = messages[index];
  if (isServerId(message.id)) return true;
  const next = messages[index + 1];
  return message.role === "user" && next?.role === "assistant" && isServerId(next.id);
}

/** Every row is one the server holds. */
export function isSettledThread(messages: Message[]): boolean {
  return messages.length > 0 && messages.every((_, index) => isSettledRow(messages, index));
}

/** The rows the server does not hold yet. */
export function unsettledRows(messages: Message[]): Message[] {
  return messages.filter((_, index) => !isSettledRow(messages, index));
}

/** Rows by id: the key the "Load earlier" hold knows its unsettled rows by. */
export function keyOf(rows: Message[]): string {
  return rows.map((message) => message.id).join(" ");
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

/** The oldest and newest rows on screen, by id, as the list last reported them. */
export type SeenRows = { oldest: string; newest: string };

/** Whether `rows` hold everything on screen; true when the list has said nothing yet. */
export function holdsSeen(rows: Message[], seen: SeenRows | null): boolean {
  if (seen === null) return true;
  return rows.some((row) => row.id === seen.oldest) && rows.some((row) => row.id === seen.newest);
}

/** A page joined to the rows on screen, each row once, and how many it added. */
export function joinPage(rows: Message[], page: Message[], older: boolean) {
  const known = new Set(rows.map((row) => row.id));
  const fresh = page.filter((row) => !known.has(row.id));
  return { added: fresh.length, joined: older ? [...fresh, ...rows] : [...rows, ...fresh] };
}
