import type { TodoDue } from "@/features/todos/model/dueDate";
import { repeatMessageKey } from "@/features/todos/model/repeatLabel";
import type { RecurrenceRule } from "@/lib/api";
import { isSameDay } from "@/lib/datetime/calendarGrid";
import { formatDate } from "@/lib/datetime/format";

type Translate = (key: string) => string;

/** A day's words: Today, Tomorrow, else the day ("Sat, Nov 29"), with its year when it is another. */
export function dayLabel(date: Date, t: Translate, now: Date = new Date()): string {
  if (isSameDay(date, now)) return t("todos.group_today");
  const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
  if (isSameDay(date, tomorrow)) return t("todos.group_tomorrow");
  return formatDate(date, date.getFullYear() === now.getFullYear() ? "weekdayDate" : "monthDayYear");
}

/**
 * A to-do's when, in words: its day, its time when it has one, and its repeat ("Today, 6:00 PM",
 * "Fri, Nov 27, 6:00 PM · Every week"). Null with no date. The quick-add bar and a to-do's page
 * say it the same way.
 */
export function whenLabel(
  due: TodoDue | null, repeat: RecurrenceRule | null, t: Translate, now: Date = new Date(),
): string | null {
  if (!due) return null;
  const day = dayLabel(due.date, t, now);
  const when = due.hasTime ? `${day}, ${formatDate(due.date, "time")}` : day;
  return repeat ? `${when} · ${t(repeatMessageKey(repeat))}` : when;
}
