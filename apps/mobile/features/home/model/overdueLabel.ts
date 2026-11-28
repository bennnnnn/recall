import i18n from "@/lib/i18n";
import { formatDate } from "@/lib/datetime/format";
import type { TodoDue } from "@/features/todos/model/dueDate";

const DAY_MS = 24 * 60 * 60 * 1000;

/**
 * The home's overdue line, said as when it was due, never as a count of days late ("4d
 * overdue"): the home greets, it does not scold. Today names its time, yesterday is
 * "yesterday", and anything older its date ("Nov 24"), with the year when it was another
 * year: a weekday's name ("Tuesday") would not say which week.
 */
export function overdueLabel(due: TodoDue, now: Date = new Date()): string {
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const startOfDue = new Date(due.date.getFullYear(), due.date.getMonth(), due.date.getDate());
  const daysAgo = Math.round((startOfToday.getTime() - startOfDue.getTime()) / DAY_MS);

  if (daysAgo <= 0) {
    return due.hasTime
      ? i18n.t("chat.home.was_due_at", { time: formatDate(due.date, "time") })
      : i18n.t("chat.home.was_due_today");
  }
  if (daysAgo === 1) return i18n.t("chat.home.was_due_yesterday");
  const sameYear = due.date.getFullYear() === now.getFullYear();
  return i18n.t("chat.home.was_due_on", { when: formatDate(due.date, sameYear ? "monthDay" : "monthDayYear") });
}
