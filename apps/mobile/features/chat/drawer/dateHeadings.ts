import type { Chat, ChatList } from "@/lib/api";
import { CHAT_DATE_SECTIONS, type ChatListSectionKey } from "@/features/chat/model/listSections";
import { firstDayOfWeek, startOfDay } from "@/lib/datetime/calendarGrid";
import { formatDate } from "@/lib/datetime/format";

type DatedChat = { chat: Chat; section: ChatListSectionKey };
type DateGroup = { key: string; title: string; chats: DatedChat[] };

/** "November", or "November 2025" for another year; a heading opens on a capital in every language. */
function monthTitle(date: Date, now: Date): string {
  const name = formatDate(date, date.getFullYear() === now.getFullYear() ? "month" : "monthYear");
  return name.charAt(0).toLocaleUpperCase() + name.slice(1);
}

/**
 * The dated chats under the drawer's headings: Today, Yesterday, This week (from the phone's
 * first day of the week), then a heading for each month (owner, 2026-12-24). Today and
 * Yesterday are the list's own sections; the rest go by the day the chat was last written in.
 */
export function dateGroups(groups: ChatList, t: (key: string) => string, now = new Date()): DateGroup[] {
  const sinceWeekStart = (now.getDay() - firstDayOfWeek() + 7) % 7;
  const week = startOfDay(now, -sinceWeekStart).getTime();
  const found = new Map<string, DateGroup>();
  for (const section of CHAT_DATE_SECTIONS) {
    for (const chat of groups[section]) {
      const date = new Date(chat.updated_at);
      let key: string = section;
      if (section !== "today" && section !== "yesterday") {
        key = date.getTime() >= week ? "this_week" : `${date.getFullYear()}-${date.getMonth() + 1}`;
      }
      let group = found.get(key);
      if (!group) {
        const title = /^\d/.test(key) ? monthTitle(date, now) : t(`drawer.${key}`);
        found.set(key, (group = { key, title, chats: [] }));
      }
      group.chats.push({ chat, section });
    }
  }
  return [...found.values()];
}
