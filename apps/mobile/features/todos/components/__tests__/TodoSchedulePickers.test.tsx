import { createRef } from "react";
import { act, fireEvent, render } from "@testing-library/react-native";

import { TodoEditorSheet, type TodoEditorHandle } from "@/features/todos/components/TodoEditorSheet";
import { TodoQuickAdd } from "@/features/todos/components/TodoQuickAdd";
import { defaultDueDate } from "@/features/todos/model/dueDate";
import type { Todo } from "@/lib/api";
import { isSameDay } from "@/lib/datetime/calendarGrid";
import { timeFromDate } from "@/lib/datetime/clockDial";

type TimeOfDay = { hour: number; minute: number };
type DateDialog = {
  visible: boolean; value: Date; onConfirm: (date: Date) => void; onCancel: () => void;
  footer?: (draft: Date, none: boolean) => React.ReactNode;
  none?: { label: string; onConfirm: () => void };
};
type TimeDialog = {
  visible: boolean; value: TimeOfDay; onConfirm: (time: TimeOfDay) => void; onCancel: () => void;
  none?: { label: string; onConfirm: () => void };
};
let mockDate: DateDialog;
/** The day the calendar holds, when a test has moved it off the one it opened on. */
let mockDraft: Date | null = null;
const mockTimes = new Map<string, TimeDialog>();
/** The open clock, else the last one drawn. */
const clock = (): TimeDialog => [...mockTimes.values()].find((props) => props.visible) ?? [...mockTimes.values()].at(-1)!;
// The calendar draws what it is given under the days (the bar's Time and Repeat rows).
jest.mock("@/ui/pickers/DatePickerDialog", () => ({
  DatePickerDialog: (props: DateDialog) => {
    mockDate = props;
    const { View } = jest.requireActual("react-native") as typeof import("react-native");
    return props.visible && props.footer ? <View>{props.footer(mockDraft ?? props.value, false)}</View> : null;
  },
}));
jest.mock("@/ui/pickers/TimePickerDialog", () => ({
  // Two clocks on a page (its Time line's and the calendar's): each kept by its own id.
  TimePickerDialog: (props: TimeDialog) => {
    const id = (jest.requireActual("react") as typeof import("react")).useId();
    mockTimes.set(id, props);
    return null;
  },
}));
jest.mock("@/lib/i18n", () => ({
  __esModule: true,
  default: { t: (key: string) => key },
  ensureLocale: jest.fn(),
}));
jest.mock("@/lib/theme/colors", () => ({ useTheme: () => ({}) }));
jest.mock("@/ui/icons/Icon", () => ({ Icon: () => null }));
jest.mock("@/lib/haptics", () => ({ selection: jest.fn(), tap: jest.fn() }));
// The detail page asks the server for Remind at; signed out here, it asks nothing.
jest.mock("@/contexts/AuthContext", () => ({ useAuthOptional: () => null }));
jest.mock("@/lib/api", () => ({ api: { previewReminder: jest.fn() } }));
// Any ask for notifications: opening a picker asks none (the save does, useTodosActions).
const mockAsk = jest.fn(async () => true);
jest.mock("@/features/todos/model/todoReminders", () => ({
  ensureNotificationPermission: () => mockAsk(),
}));
jest.mock("@/features/notifications/model/pushNotifications", () => ({
  requestNotificationPermission: () => mockAsk(),
  ensureNotificationPermission: () => mockAsk(),
}));
jest.mock("@/ui/overlay/Sheet", () => {
  const { View } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    Sheet: ({ visible, children }: { visible: boolean; children: React.ReactNode }) =>
      (visible ? <View>{children}</View> : null),
  };
});

const original = new Date(2026, 8, 4, 9, 30);
const timed = (date: Date) => ({ date, hasTime: true });
const todo = { id: "todo-a", content: "Call Mom", due_at: original.toISOString(), checked: false } as Todo;
function editProps(save = jest.fn(), extra: Record<string, unknown> = {}) {
  return { visible: true, saving: false, todos: [todo], editTodo: todo, onClose: jest.fn(), onSave: save, ...extra };
}
let ref = createRef<TodoEditorHandle>();
beforeEach(() => {
  jest.clearAllMocks();
  mockTimes.clear();
  mockDraft = null;
  ref = createRef<TodoEditorHandle>();
});
/** A saved to-do's page, which saves what changed when it is left. */
function editPage(save: jest.Mock, extra: Record<string, unknown> = {}) {
  return <TodoEditorSheet ref={ref} {...editProps(save, extra)} />;
}
const leave = () => act(() => { ref.current?.leave(); });
/** A new to-do's bar: its words, then Send. */
function quickAdd(save: jest.Mock) {
  return <TodoQuickAdd visible saving={false} todos={[]} onClose={jest.fn()} onSave={save} />;
}

it("creates a reminder from one calendar: the clock opens from its Time row and comes back", async () => {
  const save = jest.fn();
  const ui = await render(quickAdd(save));
  await fireEvent.changeText(ui.getByTestId("todo-quick-add-input"), "Call Mom");
  expect(mockDate.visible).toBe(false);
  await fireEvent.press(ui.getByTestId("todo-quick-add-when"));
  expect(mockDate.visible).toBe(true);
  await fireEvent.press(ui.getByTestId("todo-when-time"));
  expect(mockDate.visible).toBe(false);
  expect(clock().visible).toBe(true);
  await act(() => { clock().onConfirm({ hour: 17, minute: 45 }); });
  // Back on the calendar, the time shown under the days.
  expect(clock().visible).toBe(false);
  expect(mockDate.visible).toBe(true);
  expect(ui.getByTestId("todo-when-time").props.accessibilityLabel).toMatch(/^todos.time_label, /);
  await act(() => { mockDate.onConfirm(new Date(2026, 9, 12, 0, 0)); });
  expect(mockDate.visible).toBe(false);
  await fireEvent.press(ui.getByTestId("todo-quick-add-send"));
  expect(save).toHaveBeenCalledWith("Call Mom", timed(new Date(2026, 9, 12, 17, 45)), null, "General", []);
  // The time picker opened for a new reminder, and nothing asked for notifications.
  expect(mockAsk).not.toHaveBeenCalled();
});

it("keeps the day picked when the clock is opened from the calendar", async () => {
  const save = jest.fn();
  const ui = await render(quickAdd(save));
  await fireEvent.changeText(ui.getByTestId("todo-quick-add-input"), "Gym");
  await fireEvent.press(ui.getByTestId("todo-quick-add-when"));
  // The day the calendar holds when Time is tapped: its footer is given it.
  mockDraft = new Date(2026, 11, 3);
  await ui.rerender(quickAdd(save));
  await fireEvent.press(ui.getByTestId("todo-when-time"));
  mockDraft = null;
  await act(() => { clock().onConfirm({ hour: 7, minute: 30 }); });
  expect(isSameDay(mockDate.value, new Date(2026, 11, 3))).toBe(true);
  await act(() => { mockDate.onConfirm(mockDate.value); });
  await fireEvent.press(ui.getByTestId("todo-quick-add-send"));
  expect(save).toHaveBeenCalledWith("Gym", timed(new Date(2026, 11, 3, 7, 30)), null, "General", []);
});

it("Cancel on the clock goes back to the calendar with nothing changed", async () => {
  const ui = await render(quickAdd(jest.fn()));
  await fireEvent.press(ui.getByTestId("todo-quick-add-when"));
  await fireEvent.press(ui.getByTestId("todo-when-time"));
  await act(() => { clock().onCancel(); });
  expect(mockDate.visible).toBe(true);
  expect(ui.getByTestId("todo-when-time").props.accessibilityLabel).toBe("todos.time_label, todos.no_time");
});

it("takes the time alone off from the clock's No time, keeping the day", async () => {
  const save = jest.fn();
  const ui = await render(quickAdd(save));
  await fireEvent.changeText(ui.getByTestId("todo-quick-add-input"), "Gym");
  await fireEvent.press(ui.getByTestId("todo-quick-add-when"));
  await fireEvent.press(ui.getByTestId("todo-when-time"));
  await act(() => { clock().onConfirm({ hour: 7, minute: 30 }); });
  await fireEvent.press(ui.getByTestId("todo-when-time"));
  // No time switched on in the clock, then OK.
  expect(clock().none?.label).toBe("todos.no_time");
  await act(() => { clock().none?.onConfirm(); });
  expect(mockDate.visible).toBe(true);
  expect(ui.getByTestId("todo-when-time").props.accessibilityLabel).toBe("todos.time_label, todos.no_time");
  await act(() => { mockDate.onConfirm(new Date(2026, 11, 3)); });
  await fireEvent.press(ui.getByTestId("todo-quick-add-send"));
  expect(save).toHaveBeenCalledWith("Gym", { date: new Date(2026, 11, 3), hasTime: false }, null, "General", []);
});

it("on a to-do's page, the clock's No time leaves a date alone", async () => {
  const save = jest.fn();
  const ui = await render(editPage(save));
  await fireEvent.press(ui.getByTestId("todo-page-when"));
  await fireEvent.press(ui.getByTestId("todo-when-time"));
  expect(clock().none?.label).toBe("todos.no_time");
  await act(() => { clock().none?.onConfirm(); });
  await act(() => { mockDate.onConfirm(mockDate.value); });
  await leave();
  expect(save).toHaveBeenCalledWith("Call Mom", { date: new Date(2026, 8, 4), hasTime: false }, null, "General", []);
});

it("a time picked on a new to-do is today's, and the calendar comes back with today picked", async () => {
  const save = jest.fn();
  const ui = await render(quickAdd(save));
  await fireEvent.changeText(ui.getByTestId("todo-quick-add-input"), "Run");
  await fireEvent.press(ui.getByTestId("todo-quick-add-when"));
  await fireEvent.press(ui.getByTestId("todo-when-time"));
  await act(() => { clock().onConfirm({ hour: 18, minute: 0 }); });
  expect(isSameDay(mockDate.value, new Date())).toBe(true);
  await act(() => { mockDate.onConfirm(mockDate.value); });
  await fireEvent.press(ui.getByTestId("todo-quick-add-send"));
  const today = new Date();
  expect(save).toHaveBeenCalledWith("Run", timed(new Date(today.getFullYear(), today.getMonth(), today.getDate(), 18, 0)), null, "General", []);
});

it("takes the date off from the calendar, its repeat with it", async () => {
  const save = jest.fn();
  const ui = await render(quickAdd(save));
  await fireEvent.changeText(ui.getByTestId("todo-quick-add-input"), "Stretch");
  await fireEvent.press(ui.getByTestId("todo-quick-add-when"));
  expect(mockDate.none?.label).toBe("todos.no_date");
  await act(() => { mockDate.onConfirm(new Date(2026, 9, 12)); });
  await fireEvent.press(ui.getByTestId("todo-quick-add-when"));
  // No date switched on in the calendar, then OK.
  await act(() => { mockDate.none?.onConfirm(); });
  expect(ui.getByTestId("todo-quick-add-when").props.accessibilityLabel).toBe("todos.date_label");
  await fireEvent.press(ui.getByTestId("todo-quick-add-send"));
  expect(save).toHaveBeenCalledWith("Stretch", null, null, "General", []);
});

it("creates a plain to-do without opening the date picker", async () => {
  const save = jest.fn();
  const ui = await render(quickAdd(save));
  await fireEvent.changeText(ui.getByTestId("todo-quick-add-input"), "Buy milk");
  await fireEvent.press(ui.getByTestId("todo-quick-add-send"));
  expect(save).toHaveBeenCalledWith("Buy milk", null, null, "General", []);
});

it("shows the page's when as four lines: Date, Time, Remind at, Repeat", async () => {
  const ui = await render(editPage(jest.fn()));
  expect(ui.getByTestId("todo-page-when")).toBeTruthy();
  expect(ui.getByTestId("todo-page-time").props.accessibilityLabel).toMatch(/^todos.time_label, /);
  expect(ui.getByLabelText(/^todos.remind_at/)).toBeTruthy();
  expect(ui.getByTestId("todo-page-repeat").props.accessibilityLabel).toBe("todos.repeat_label, todos.repeat_none");
});

it("the page's Time line opens the clock: a new time keeps the day", async () => {
  const save = jest.fn();
  const ui = await render(editPage(save));
  await fireEvent.press(ui.getByTestId("todo-page-time"));
  expect(clock().visible).toBe(true);
  expect(mockDate.visible).toBe(false);
  await act(() => { clock().onConfirm({ hour: 16, minute: 45 }); });
  expect(clock().visible).toBe(false);
  await leave();
  expect(save).toHaveBeenCalledWith("Call Mom", timed(new Date(2026, 8, 4, 16, 45)), null, "General", []);
});

it("the page's Time line's No time leaves a date alone", async () => {
  const save = jest.fn();
  const ui = await render(editPage(save));
  await fireEvent.press(ui.getByTestId("todo-page-time"));
  await act(() => { clock().none?.onConfirm(); });
  await leave();
  expect(save).toHaveBeenCalledWith("Call Mom", { date: new Date(2026, 8, 4), hasTime: false }, null, "General", []);
});

it("a time from the Time line on an undated to-do is today's", async () => {
  const save = jest.fn();
  const undated = { ...todo, due_at: null } as Todo;
  const ui = await render(editPage(save, { editTodo: undated }));
  await fireEvent.press(ui.getByTestId("todo-page-time"));
  await act(() => { clock().onConfirm({ hour: 18, minute: 0 }); });
  await leave();
  const today = new Date();
  expect(save).toHaveBeenCalledWith("Call Mom", timed(new Date(today.getFullYear(), today.getMonth(), today.getDate(), 18, 0)), null, "General", []);
});

it("the page's Repeat line picks a repeat from its menu", async () => {
  const save = jest.fn();
  const ui = await render(editPage(save));
  await fireEvent.press(ui.getByTestId("todo-page-repeat"));
  await fireEvent.press(ui.getByLabelText("todos.repeat_weekly"));
  await leave();
  expect(save).toHaveBeenCalledWith("Call Mom", timed(original), "weekly", "General", []);
});

it("drops the clock's answer once the page is gone", async () => {
  const save = jest.fn();
  const ui = await render(editPage(save));
  await fireEvent.press(ui.getByTestId("todo-page-time"));
  const late = clock().onConfirm;
  await ui.unmount();
  await act(() => { late({ hour: 7, minute: 0 }); });
  expect(save).not.toHaveBeenCalled();
});

it("turns the Time and Repeat rows off while No date is on: OK drops them", async () => {
  const ui = await render(quickAdd(jest.fn()));
  await fireEvent.changeText(ui.getByTestId("todo-quick-add-input"), "Stretch");
  await fireEvent.press(ui.getByTestId("todo-quick-add-when"));
  const rows = await render(<>{mockDate.footer!(mockDate.value, true)}</>);
  for (const id of ["todo-when-time", "todo-when-repeat"]) {
    expect(rows.getByTestId(id).props.accessibilityState).toEqual({ disabled: true });
  }
  expect(rows.getByTestId("todo-when-repeat").props.accessibilityLabel).toBe("todos.repeat_label, todos.repeat_none");
});

it("removes a date and its repeat rule together: the calendar's No date, then OK", async () => {
  const save = jest.fn();
  const repeating = { ...todo, recurrence_rule: "weekly" as const };
  const ui = await render(editPage(save, { editTodo: repeating }));
  await fireEvent.press(ui.getByTestId("todo-page-when"));
  expect(mockDate.none?.label).toBe("todos.no_date");
  await act(() => { mockDate.none?.onConfirm(); });
  await leave();
  expect(save).toHaveBeenCalledWith("Call Mom", null, null, "General", []);
});

it("edits the day and the time in one calendar, keeping the other part", async () => {
  const save = jest.fn();
  const ui = await render(editPage(save));
  await fireEvent.press(ui.getByTestId("todo-page-when"));
  expect(mockDate.value).toEqual(original);
  await fireEvent.press(ui.getByTestId("todo-when-time"));
  expect(clock().value).toEqual({ hour: 9, minute: 30 });
  await act(() => { clock().onConfirm({ hour: 14, minute: 15 }); });
  await act(() => { mockDate.onConfirm(new Date(2026, 10, 2, 0, 0)); });
  await leave();
  expect(save).toHaveBeenCalledTimes(1);
  expect(save).toHaveBeenCalledWith("Call Mom", timed(new Date(2026, 10, 2, 14, 15)), null, "General", []);
});

// The page saves only what changed: a to-do left as it was saves nothing.
it.each(["date", "time"] as const)("cancels a %s selection without changing the due date", async (step) => {
  const save = jest.fn();
  const ui = await render(editPage(save));
  await fireEvent.press(ui.getByTestId("todo-page-when"));
  if (step === "time") {
    await fireEvent.press(ui.getByTestId("todo-when-time"));
    expect(clock().visible).toBe(true);
    await act(() => { clock().onCancel(); });
    expect(mockDate.visible).toBe(true);
  }
  await act(() => { mockDate.onCancel(); });
  expect(mockDate.visible).toBe(false);
  await leave();
  expect(save).not.toHaveBeenCalled();
});

it("ignores a picker answer after unmount", async () => {
  const save = jest.fn();
  const ui = await render(editPage(save));
  await fireEvent.press(ui.getByTestId("todo-page-when"));
  const answer = mockDate.onConfirm;
  await ui.unmount();
  await act(() => { answer(new Date(2027, 0, 1)); });
  expect(save).not.toHaveBeenCalled();
});

it("drops an earlier to-do's picker answer after changing targets", async () => {
  const save = jest.fn();
  const ui = await render(editPage(save));
  await fireEvent.press(ui.getByTestId("todo-page-when"));
  const stale = mockDate.onConfirm;
  const other = { ...todo, id: "todo-b" } as Todo;
  await ui.rerender(editPage(save, { editTodo: other }));
  await fireEvent.press(ui.getByTestId("todo-page-when"));
  await act(() => { stale(new Date(2027, 0, 1)); });
  expect(mockDate.visible).toBe(true);
  await act(() => { mockDate.onCancel(); });
  await leave();
  expect(save).not.toHaveBeenCalled();
});

it("closes but keeps the date when OK arrives while saving", async () => {
  const save = jest.fn();
  const ui = await render(editPage(save));
  await fireEvent.press(ui.getByTestId("todo-page-when"));
  const late = mockDate.onConfirm;
  await ui.rerender(editPage(save, { saving: true }));
  expect(mockDate.visible).toBe(false);
  await act(() => { late(new Date(2027, 0, 1)); });
  await ui.rerender(editPage(save));
  await leave();
  expect(save).not.toHaveBeenCalled();
});

it("saves a repeat change from the edit page's calendar", async () => {
  const save = jest.fn();
  const ui = await render(editPage(save));
  await fireEvent.press(ui.getByTestId("todo-page-when"));
  await fireEvent.press(ui.getByTestId("todo-when-repeat"));
  await fireEvent.press(ui.getByLabelText("todos.repeat_weekly"));
  await act(() => { mockDate.onConfirm(mockDate.value); });
  await leave();
  expect(save).toHaveBeenCalledWith("Call Mom", timed(original), "weekly", "General", []);
});

describe("a date alone", () => {
  it("is what a date picked on an undated to-do gives, and only once OK is pressed", async () => {
    const save = jest.fn();
    const ui = await render(quickAdd(save));
    await fireEvent.changeText(ui.getByTestId("todo-quick-add-input"), "Pay rent");
    await fireEvent.press(ui.getByTestId("todo-quick-add-when"));
    // Open, it starts at today and the to-do is still undated.
    expect(mockDate.visible).toBe(true);
    expect(isSameDay(mockDate.value, new Date())).toBe(true);
    expect(ui.getByTestId("todo-quick-add-when").props.accessibilityLabel).toBe("todos.date_label");
    await act(() => { mockDate.onCancel(); });
    await fireEvent.press(ui.getByTestId("todo-quick-add-send"));
    expect(save).toHaveBeenLastCalledWith("Pay rent", null, null, "General", []);

    await fireEvent.press(ui.getByTestId("todo-quick-add-when"));
    await act(() => { mockDate.onConfirm(new Date(2026, 9, 12, 14, 20)); });
    await fireEvent.press(ui.getByTestId("todo-quick-add-send"));
    expect(save).toHaveBeenLastCalledWith("Pay rent", { date: new Date(2026, 9, 12), hasTime: false }, null, "General", []);
  });

  it("gets a time from the suggested one, keeping its day; Cancel leaves it alone", async () => {
    const save = jest.fn();
    const rent = { ...todo, due_at: new Date(2026, 8, 4).toISOString(), due_has_time: false } as Todo;
    const ui = await render(editPage(save, { editTodo: rent, todos: [rent] }));
    await fireEvent.press(ui.getByTestId("todo-page-when"));
    await fireEvent.press(ui.getByTestId("todo-when-time"));
    expect(clock().visible).toBe(true);
    expect(clock().value).toEqual(timeFromDate(defaultDueDate()));
    await act(() => { clock().onCancel(); });
    await act(() => { mockDate.onCancel(); });
    await leave();
    expect(save).not.toHaveBeenCalled();

    await fireEvent.press(ui.getByTestId("todo-page-when"));
    await fireEvent.press(ui.getByTestId("todo-when-time"));
    await act(() => { clock().onConfirm({ hour: 18, minute: 0 }); });
    await act(() => { mockDate.onConfirm(mockDate.value); });
    await leave();
    expect(save).toHaveBeenLastCalledWith("Call Mom", timed(new Date(2026, 8, 4, 18, 0)), null, "General", []);
  });

  it("is what taking a time off leaves, with the day and its repeat", async () => {
    const save = jest.fn();
    const weekly = { ...todo, recurrence_rule: "weekly" as const };
    const ui = await render(editPage(save, { editTodo: weekly }));
    await fireEvent.press(ui.getByTestId("todo-page-when"));
    await fireEvent.press(ui.getByTestId("todo-when-time"));
    await act(() => { clock().none?.onConfirm(); });
    await act(() => { mockDate.onConfirm(mockDate.value); });
    await leave();
    expect(save).toHaveBeenCalledWith("Call Mom", { date: new Date(2026, 8, 4), hasTime: false }, "weekly", "General", []);
  });

  it("is what a repeat picked from the calendar on a new to-do gives: today, with no time", async () => {
    const save = jest.fn();
    const ui = await render(quickAdd(save));
    await fireEvent.changeText(ui.getByTestId("todo-quick-add-input"), "Water plants");
    await fireEvent.press(ui.getByTestId("todo-quick-add-when"));
    await fireEvent.press(ui.getByTestId("todo-when-repeat"));
    expect(mockDate.visible).toBe(false);
    await fireEvent.press(ui.getByLabelText("todos.repeat_daily"));
    // Back on the calendar, then OK on the day it opened on.
    expect(mockDate.visible).toBe(true);
    await act(() => { mockDate.onConfirm(mockDate.value); });
    // A repeat is the chip's icon; the chip's words stay the day.
    expect(ui.getByTestId("todo-quick-add-when").props.accessibilityLabel).toBe("todos.date_label, todos.group_today · todos.repeat_daily");
    await fireEvent.press(ui.getByTestId("todo-quick-add-send"));
    const today = new Date();
    const day = new Date(today.getFullYear(), today.getMonth(), today.getDate());
    expect(save).toHaveBeenCalledWith("Water plants", { date: day, hasTime: false }, "daily", "General", []);
  });
});
