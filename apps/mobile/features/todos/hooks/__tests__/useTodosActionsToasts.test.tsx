import React from "react";
import { act, render } from "@testing-library/react-native";
import { useTodosActions } from "@/features/todos/hooks/useTodosActions";
import { api, type Todo } from "@/lib/api";

const mockFeedback = { success: jest.fn(), info: jest.fn(), error: jest.fn() };
let mockConfirm = true;
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 1 }));
// The count goes into the words, so the test can read how many each toast names.
jest.mock("react-i18next", () => {
  const t = (key: string, values?: { count?: number }) => (values?.count === undefined ? key : `${key}:${values.count}`);
  return { useTranslation: () => ({ t, i18n: { language: "en" }, ready: true }) };
});
jest.mock("@/lib/i18n", () => ({ __esModule: true, default: { t: (key: string) => key }, ensureLocale: jest.fn() }));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => mockFeedback }));
jest.mock("@/ui/overlay/dialogs", () => ({
  confirmDialog: jest.fn(async () => mockConfirm), alertDialog: jest.fn(), offerSettings: jest.fn(),
}));
jest.mock("@/lib/haptics", () => ({ notifyDestructive: jest.fn() }));
jest.mock("@/features/todos/model/reminderSeen", () => ({ markReminderIdsSeen: jest.fn(async () => undefined) }));
jest.mock("@/features/todos/model/todoReminders", () => ({
  syncTodoReminders: jest.fn(), cancelTodoReminder: jest.fn(async () => undefined),
}));
jest.mock("@/lib/api", () => ({
  api: { createTodo: jest.fn(), updateTodo: jest.fn(), deleteTodo: jest.fn(), clearDoneTodos: jest.fn() },
}));
const mockApi = jest.mocked(api);

const A: Todo = { id: "a", content: "Tea", topic: "General", checked: false,
  due_at: "2026-09-04T18:00:00.000Z", sort_order: null, chat_id: null,
  created_at: "2026-09-04", updated_at: "2026-09-04", notify_at: null };
const B: Todo = { ...A, id: "b", content: "Books" };
const C: Todo = { ...A, id: "c", content: "Rent" };
let rows: Todo[];
const setTodos = jest.fn((update: React.SetStateAction<Todo[]>) => {
  rows = typeof update === "function" ? update(rows) : update;
});
const refresh = jest.fn(async () => undefined);
let actions: ReturnType<typeof useTodosActions>;
function Probe() {
  const result = useTodosActions({ token: "token", userId: "user", todos: rows, setTodos, refresh, getTodos: () => rows });
  React.useLayoutEffect(() => { actions = result; });
  return null;
}

beforeEach(() => {
  jest.clearAllMocks();
  rows = [A, B, C];
  mockConfirm = true;
});

it("a tick says it is done, and an untick says it is not", async () => {
  mockApi.updateTodo.mockResolvedValueOnce({ ...A, checked: true });
  await render(<Probe />);
  await act(async () => { await actions.handleToggle(A); });
  expect(mockFeedback.success).toHaveBeenCalledWith("todos.toast_done", { icon: "check" });

  mockApi.updateTodo.mockResolvedValueOnce({ ...A, checked: false });
  await act(async () => { await actions.handleToggle(rows[0]); });
  expect(mockFeedback.info).toHaveBeenCalledWith("todos.toast_undone", { icon: "circle" });
});

it("a tick that failed says only its error", async () => {
  mockApi.updateTodo.mockRejectedValueOnce(new Error("offline"));
  await render(<Probe />);
  await act(async () => { await actions.handleToggle(A); });
  expect(mockFeedback.success).not.toHaveBeenCalled();
  expect(mockFeedback.error).toHaveBeenCalled();
});

it("one to-do marked done says it as one; several say how many saved", async () => {
  mockApi.updateTodo.mockImplementation(async (_token, id) => ({ ...rows.find((row) => row.id === id)!, checked: true }));
  await render(<Probe />);
  await act(async () => { await actions.handleMarkDone([A.id]); });
  expect(mockFeedback.success).toHaveBeenLastCalledWith("todos.toast_done", { icon: "check" });

  mockApi.updateTodo.mockRejectedValueOnce(new Error("offline"));
  await act(async () => { await actions.handleMarkDone([B.id, C.id]); });
  expect(mockFeedback.success).toHaveBeenLastCalledWith("todos.toast_done_many:1", { icon: "check" });
});

it("a delete says so once it is gone; a cancelled one says nothing", async () => {
  mockApi.deleteTodo.mockResolvedValue(undefined as never);
  await render(<Probe />);
  mockConfirm = false;
  await act(async () => { actions.handleDeleteItem(A); });
  expect(mockFeedback.info).not.toHaveBeenCalled();

  mockConfirm = true;
  await act(async () => { actions.handleDeleteItem(A); });
  await act(async () => {});
  expect(mockFeedback.info).toHaveBeenCalledWith("todos.toast_deleted", { icon: "trash" });
});

it("deleting several says how many went", async () => {
  mockApi.deleteTodo.mockResolvedValue(undefined as never);
  await render(<Probe />);
  await act(async () => { await actions.handleDeleteMany([A.id, B.id]); });
  expect(mockFeedback.info).toHaveBeenCalledWith("todos.toast_deleted_many:2", { icon: "trash" });
});

describe("ticking a sub-task on the list", () => {
  const withLines = (): Todo => ({ ...A, subtasks: [
    { id: "s1", content: "Sunscreen", checked: false },
    { id: "s2", content: "Hat", checked: false },
  ] });

  it("shows the tick at once and saves the whole checklist; the to-do stays open", async () => {
    rows = [withLines()];
    mockApi.updateTodo.mockImplementation(async () => rows[0]!);
    await render(<Probe />);
    await act(async () => { actions.handleToggleSubtask(rows[0]!, "s1"); });
    expect(rows[0]!.subtasks?.map((item) => item.checked)).toEqual([true, false]);
    expect(rows[0]!.checked).toBe(false);
    await act(async () => {});
    expect(mockApi.updateTodo).toHaveBeenCalledWith("token", A.id, { subtasks: [
      { id: "s1", content: "Sunscreen", checked: true },
      { id: "s2", content: "Hat", checked: false },
    ] });
    expect(mockFeedback.success).not.toHaveBeenCalled();
  });

  it("two quick ticks save one after the other, the second with both", async () => {
    rows = [withLines()];
    const answers: ((value: Todo) => void)[] = [];
    mockApi.updateTodo.mockImplementation(() => new Promise<Todo>((resolve) => { answers.push(resolve); }));
    await render(<Probe />);
    await act(async () => {
      actions.handleToggleSubtask(rows[0]!, "s1");
      actions.handleToggleSubtask(rows[0]!, "s2");
    });
    expect(mockApi.updateTodo).toHaveBeenCalledTimes(1);
    await act(async () => { answers[0]!(rows[0]!); });
    expect(mockApi.updateTodo).toHaveBeenCalledTimes(2);
    expect(mockApi.updateTodo.mock.calls[1]![2]).toEqual({ subtasks: [
      { id: "s1", content: "Sunscreen", checked: true },
      { id: "s2", content: "Hat", checked: true },
    ] });
    await act(async () => { answers[1]!(rows[0]!); });
  });

  it("a tick of the to-do waits for its sub-task saves, so they cannot land after it", async () => {
    rows = [withLines()];
    const answers: ((value: Todo) => void)[] = [];
    mockApi.updateTodo.mockImplementation(() => new Promise<Todo>((resolve) => { answers.push(resolve); }));
    await render(<Probe />);
    await act(async () => { actions.handleToggleSubtask(rows[0]!, "s1"); });
    let ticking!: Promise<void>;
    await act(async () => { ticking = actions.handleToggle(rows[0]!); });
    // Only the sub-task save is out; the tick waits for its answer.
    expect(mockApi.updateTodo).toHaveBeenCalledTimes(1);
    expect(mockApi.updateTodo.mock.calls[0]![2]).toHaveProperty("subtasks");
    await act(async () => { answers[0]!({ ...rows[0]! }); });
    expect(mockApi.updateTodo).toHaveBeenCalledTimes(2);
    expect(mockApi.updateTodo.mock.calls[1]![2]).toEqual({ checked: true });
    await act(async () => { answers[1]!({ ...rows[0]!, checked: true }); await ticking; });
  });

  it("a line ticked while the to-do's tick waits is saved before it, never lost", async () => {
    rows = [withLines()];
    const answers: ((value: Todo) => void)[] = [];
    mockApi.updateTodo.mockImplementation(() => new Promise<Todo>((resolve) => { answers.push(resolve); }));
    await render(<Probe />);
    await act(async () => { actions.handleToggleSubtask(rows[0]!, "s1"); });
    let ticking!: Promise<void>;
    await act(async () => { ticking = actions.handleToggle(rows[0]!); });
    await act(async () => { actions.handleToggleSubtask(rows[0]!, "s2"); });
    const firstSaved: Todo = { ...withLines(), subtasks: [
      { id: "s1", content: "Sunscreen", checked: true },
      { id: "s2", content: "Hat", checked: false },
    ] };
    await act(async () => { answers[0]!(firstSaved); });
    // The second line's save goes next, with both ticked; the to-do's tick still waits.
    expect(mockApi.updateTodo).toHaveBeenCalledTimes(2);
    expect(mockApi.updateTodo.mock.calls[1]![2]).toEqual({ subtasks: [
      { id: "s1", content: "Sunscreen", checked: true },
      { id: "s2", content: "Hat", checked: true },
    ] });
    const bothSaved: Todo = { ...withLines(), subtasks: [
      { id: "s1", content: "Sunscreen", checked: true },
      { id: "s2", content: "Hat", checked: true },
    ] };
    await act(async () => { answers[1]!(bothSaved); });
    expect(mockApi.updateTodo).toHaveBeenCalledTimes(3);
    expect(mockApi.updateTodo.mock.calls[2]![2]).toEqual({ checked: true });
    await act(async () => { answers[2]!({ ...bothSaved, checked: true }); await ticking; });
  });

  it("shows the to-do busy while its tick waits for the sub-task saves", async () => {
    rows = [withLines()];
    const answers: ((value: Todo) => void)[] = [];
    mockApi.updateTodo.mockImplementation(() => new Promise<Todo>((resolve) => { answers.push(resolve); }));
    await render(<Probe />);
    await act(async () => { actions.handleToggleSubtask(rows[0]!, "s1"); });
    expect(actions.busyTodoIds.has(A.id)).toBe(false);
    let ticking!: Promise<void>;
    await act(async () => { ticking = actions.handleToggle(rows[0]!); });
    expect(actions.busyTodoIds.has(A.id)).toBe(true);
    await act(async () => { answers[0]!({ ...rows[0]! }); });
    await act(async () => { answers[1]!({ ...rows[0]!, checked: true }); await ticking; });
    expect(actions.busyTodoIds.has(A.id)).toBe(false);
  });

  it("another visit's change to the to-do (Home's card) waits for these sub-task saves too", async () => {
    rows = [withLines()];
    const answers: ((value: Todo) => void)[] = [];
    mockApi.updateTodo.mockImplementation(() => new Promise<Todo>((resolve) => { answers.push(resolve); }));
    let home!: ReturnType<typeof useTodosActions>;
    function HomeProbe() {
      const result = useTodosActions({ token: "token", userId: "user", todos: rows, setTodos, refresh, getTodos: () => rows });
      React.useLayoutEffect(() => { home = result; });
      return null;
    }
    await render(<><Probe /><HomeProbe /></>);
    await act(async () => { actions.handleToggleSubtask(rows[0]!, "s1"); });
    let ticking!: Promise<void>;
    await act(async () => { ticking = home.handleToggle(rows[0]!); });
    expect(mockApi.updateTodo).toHaveBeenCalledTimes(1);
    await act(async () => { answers[0]!({ ...rows[0]! }); });
    expect(mockApi.updateTodo).toHaveBeenCalledTimes(2);
    expect(mockApi.updateTodo.mock.calls[1]![2]).toEqual({ checked: true });
    await act(async () => { answers[1]!({ ...rows[0]!, checked: true }); await ticking; });
  });

  it("a sub-task save queued during an edit waits for it, then sends the saved lines' real ids", async () => {
    rows = [withLines()];
    const answers: ((value: Todo) => void)[] = [];
    mockApi.updateTodo.mockImplementation(() => new Promise<Todo>((resolve) => { answers.push(resolve); }));
    await render(<Probe />);
    await act(async () => { actions.openTodoEditor(rows[0]!); });
    let editing!: Promise<boolean>;
    await act(async () => {
      editing = actions.handleUpdateTodo(rows[0]!, "Tea", null, null, "General", false, [
        { key: "s1", id: "s1", content: "Sunscreen", checked: false },
        { key: "new", content: "Towel", checked: false },
      ]);
    });
    await act(async () => { actions.handleToggleSubtask(rows[0]!, "s1"); });
    // The edit is out; the sub-task save waits for it.
    expect(mockApi.updateTodo).toHaveBeenCalledTimes(1);
    const saved: Todo = { ...rows[0]!, subtasks: [
      { id: "s1", content: "Sunscreen", checked: false },
      { id: "t9", content: "Towel", checked: false },
    ] };
    await act(async () => { answers[0]!(saved); await editing; });
    expect(mockApi.updateTodo).toHaveBeenCalledTimes(2);
    const sent = (mockApi.updateTodo.mock.calls[1]![2] as { subtasks: { id: string }[] }).subtasks;
    expect(sent.map((line) => line.id)).toEqual(["s1", "t9"]);
    await act(async () => { answers[1]!(saved); });
  });

  it("a failed save says so and reads the list again", async () => {
    rows = [withLines()];
    mockApi.updateTodo.mockRejectedValueOnce(new Error("offline"));
    await render(<Probe />);
    await act(async () => { actions.handleToggleSubtask(rows[0]!, "s1"); });
    await act(async () => {});
    expect(mockFeedback.error).toHaveBeenCalled();
    expect(refresh).toHaveBeenCalledWith({ silent: true, force: true, afterPending: true });
  });
});

describe("clear all done to-dos", () => {
  const doneA: Todo = { ...A, checked: true };
  const doneB: Todo = { ...B, checked: true };

  it("asks first, takes the done ones off at once, says how many went, and reads the list again", async () => {
    rows = [doneA, doneB, C];
    mockApi.clearDoneTodos.mockResolvedValue({ deleted: 5 });
    await render(<Probe />);
    await act(async () => { await actions.handleClearDone(); });
    expect(rows.map((row) => row.id)).toEqual(["c"]);
    expect(mockFeedback.info).toHaveBeenCalledWith("todos.toast_deleted_many:5", { icon: "trash" });
    expect(refresh).toHaveBeenCalledWith({ silent: true, force: true, afterPending: true });
  });

  it("waits for an untick still out, so the server clears only what is done there too", async () => {
    rows = [doneA, C];
    let answer!: (value: Todo) => void;
    mockApi.updateTodo.mockImplementationOnce(() => new Promise<Todo>((resolve) => { answer = resolve; }));
    mockApi.clearDoneTodos.mockResolvedValue({ deleted: 0 });
    await render(<Probe />);
    let unticking!: Promise<void>;
    await act(async () => { unticking = actions.handleToggle(doneA); });
    let clearing!: Promise<void>;
    await act(async () => { clearing = actions.handleClearDone(); });
    expect(api.clearDoneTodos).not.toHaveBeenCalled();
    await act(async () => { answer({ ...doneA, checked: false }); await unticking; await clearing; });
    expect(api.clearDoneTodos).toHaveBeenCalledTimes(1);
    expect(rows.map((row) => row.id).sort()).toEqual(["a", "c"]);
  });

  it("does nothing when the question is answered no", async () => {
    rows = [doneA, C];
    mockConfirm = false;
    mockApi.clearDoneTodos.mockClear();
    await render(<Probe />);
    await act(async () => { await actions.handleClearDone(); });
    expect(api.clearDoneTodos).not.toHaveBeenCalled();
    expect(rows).toHaveLength(2);
  });

  it("puts the done ones back and says so when the server refuses", async () => {
    rows = [doneA, C];
    mockApi.clearDoneTodos.mockRejectedValue(new Error("offline"));
    await render(<Probe />);
    await act(async () => { await actions.handleClearDone(); });
    expect(rows.map((row) => row.id).sort()).toEqual(["a", "c"]);
    expect(mockFeedback.error).toHaveBeenCalled();
    expect(mockFeedback.info).not.toHaveBeenCalled();
  });
});
