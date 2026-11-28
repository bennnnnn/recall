import { overdueLabel } from "@/features/home/model/overdueLabel";

jest.mock("@/lib/i18n", () => ({
  __esModule: true,
  default: { t: (key: string, values?: Record<string, string>) => (values ? `${key} ${JSON.stringify(values)}` : key) },
}));
jest.mock("@/lib/datetime/format", () => ({
  formatDate: (date: Date, style: string) => `${style}:${date.getDate()}`,
}));

const NOW = new Date(2026, 10, 28, 10, 0);

describe("overdueLabel", () => {
  it.each([
    ["earlier today, with a time", { date: new Date(2026, 10, 28, 8, 30), hasTime: true }, 'chat.home.was_due_at {"time":"time:28"}'],
    ["today, a date alone", { date: new Date(2026, 10, 28), hasTime: false }, "chat.home.was_due_today"],
    ["yesterday", { date: new Date(2026, 10, 27, 9, 0), hasTime: true }, "chat.home.was_due_yesterday"],
    ["this week, by the day's name", { date: new Date(2026, 10, 24), hasTime: false }, 'chat.home.was_due_on {"when":"longWeekday:24"}'],
    ["six days ago, still by name", { date: new Date(2026, 10, 22), hasTime: false }, 'chat.home.was_due_on {"when":"longWeekday:22"}'],
    ["a week or more, by its date", { date: new Date(2026, 10, 21), hasTime: false }, 'chat.home.was_due_on {"when":"monthDay:21"}'],
  ])("%s", (_what, due, label) => {
    expect(overdueLabel(due, NOW)).toBe(label);
  });

  it("never counts days late", () => {
    expect(overdueLabel({ date: new Date(2026, 9, 1), hasTime: false }, NOW)).not.toMatch(/overdue/);
  });
});
