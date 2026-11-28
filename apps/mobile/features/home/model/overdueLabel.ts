import i18n from "@/lib/i18n";
import { formatDate } from "@/lib/datetime/format";
import type { TodoDue } from "@/features/todos/model/dueDate";

const DAY_MS = 24 * 60 * 60 * 1000;

/**
 * The home's overdue line, said as when it was due ("Was due Monday"), never as a count of
 * days late ("4d overdue"): the home greets, it does not scold.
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
  const when = daysAgo < 7 ? formatDate(due.date, "longWeekday") : formatDate(due.date, "monthDay");
  return i18n.t("chat.home.was_due_on", { when });
}
