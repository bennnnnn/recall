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
    ["two days ago, by its date, never a weekday", { date: new Date(2026, 10, 26), hasTime: true }, 'chat.home.was_due_on {"when":"monthDay:26"}'],
    ["three weeks ago, by its date", { date: new Date(2026, 10, 7), hasTime: false }, 'chat.home.was_due_on {"when":"monthDay:7"}'],
    ["another year, with its year", { date: new Date(2025, 11, 30), hasTime: false }, 'chat.home.was_due_on {"when":"monthDayYear:30"}'],
  ])("%s", (_what, due, label) => {
    expect(overdueLabel(due, NOW)).toBe(label);
  });

  it("never counts days late", () => {
    expect(overdueLabel({ date: new Date(2026, 9, 1), hasTime: false }, NOW)).not.toMatch(/overdue/);
  });
});
