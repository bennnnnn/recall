import React from "react";
import { Alert, Linking, Text } from "react-native";
import { act, render } from "@testing-library/react-native";

import fixture from "../../../../../../docs/fixtures/error_codes.json";
import { useTodosActions } from "@/features/todos/hooks/useTodosActions";
import { ApiRequestError } from "@/lib/api/errorBody";
import type { TodoDue } from "@/features/todos/model/dueDate";
import { api, type Todo } from "@/lib/api";

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));
let mockUuid = 0;
jest.mock("expo-crypto", () => ({ randomUUID: () => `create-${++mockUuid}` }));

jest.mock("@/lib/i18n", () => ({
  __esModule: true,
  default: { t: (key: string) => key },
  ensureLocale: jest.fn(),
}));

jest.mock("i18next", () => ({ __esModule: true, default: { t: (key: string) => key } }));
jest.mock("@/contexts/actionFeedbackCore", () => ({
  useActionFeedbackOptional: () => null,
}));

jest.mock("@/features/todos/model/todoReminders", () => ({
  cancelTodoReminder: jest.fn(async () => undefined),
  syncTodoReminders: jest.fn(),
}));

jest.mock("@/features/todos/model/reminderSeen", () => ({
  markReminderIdsSeen: jest.fn(),
}));

const mockAskAgain = jest.fn(async () => undefined);
const mockAllowAlerts = jest.fn(async () => "on" as "on" | "off" | "askable");
const mockShouldTell = jest.fn(() => true);
jest.mock("@/features/todos/model/reminderAlerts", () => ({
  allowReminderAlerts: () => mockAllowAlerts(),
  askAlertsAgain: () => mockAskAgain(),
  shouldTellAlertsOff: () => mockShouldTell(),
}));

jest.mock("@/lib/api", () => ({
  api: {
    createTodo: jest.fn(),
    updateTodo: jest.fn(),
    deleteTodo: jest.fn(),
  },
}));

function todo(partial: Partial<Todo> & Pick<Todo, "id" | "content">): Todo {
  return {
    topic: "General",
    checked: false,
    due_at: null,
    sort_order: null,
    chat_id: null,
    created_at: "2026-01-01T00:00:00.000Z",
    updated_at: "2026-01-01T00:00:00.000Z",
    notify_at: null,
    ...partial,
  };
}

/** A due date with a time. */
const timed = (date: Date): TodoDue => ({ date, hasTime: true });
const setTodos = jest.fn();
const refresh = jest.fn(async () => undefined);

let actions: ReturnType<typeof useTodosActions>;

function Probe({ todos }: { todos: Todo[] }) {
  const result = useTodosActions({
    token: "tok",
    userId: "user-1",
    todos,
    setTodos,
    refresh,
  });
  React.useLayoutEffect(() => {
    actions = result;
  }, [result]);
  return <Text>todos actions</Text>;
}

describe("useTodosActions reminders", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    jest.spyOn(Alert, "alert").mockImplementation(() => {});
  });

  it("creates optimistically and closes the sheet only after the API succeeds", async () => {
    let finish: (created: Todo) => void = () => undefined;
    (api.createTodo as jest.Mock).mockReturnValue(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
    const onCreated = jest.fn();
    const due = new Date("2026-08-24T18:00:00.000Z");
    await act(async () => {
      render(<Probe todos={[]} />);
    });

    let createPromise: Promise<void> = Promise.resolve();
    await act(async () => {
      createPromise = actions.handleCreateTodo("Call mom", timed(due), onCreated);
      await Promise.resolve();
    });

    expect(onCreated).not.toHaveBeenCalled();
    expect(setTodos).toHaveBeenCalled();
    const addUpdater = setTodos.mock.calls[0][0] as (prev: Todo[]) => Todo[];
    const added = addUpdater([]);
    expect(added[0]).toMatchObject({
      content: "Call mom",
      due_at: due.toISOString(),
    });
    expect(added[0].id).toMatch(/^local-todo-\d+-\d+$/);
    expect(api.createTodo).toHaveBeenCalled();

    const created = todo({
      id: "server-1",
      content: "Call mom",
      due_at: due.toISOString(),
    });
    await act(async () => {
      finish(created);
      await createPromise;
    });
    expect(onCreated).toHaveBeenCalledTimes(1);
    const swapUpdater = setTodos.mock.calls.at(-1)?.[0] as (prev: Todo[]) => Todo[];
    expect(swapUpdater(added)[0]).toEqual(created);
  });

  it("rolls back an optimistic reminder when create fails", async () => {
    (api.createTodo as jest.Mock).mockRejectedValue(new Error("fail"));
    const onCreated = jest.fn();
    await act(async () => {
      render(<Probe todos={[]} />);
    });

    await act(async () => {
      await actions.handleCreateTodo(
        "Call mom",
        timed(new Date("2026-08-24T18:00:00.000Z")),
        onCreated,
      );
    });

    const addUpdater = setTodos.mock.calls[0][0] as (prev: Todo[]) => Todo[];
    const added = addUpdater([]);
    const rollback = setTodos.mock.calls.at(-1)?.[0] as (prev: Todo[]) => Todo[];
    expect(rollback(added)).toEqual([]);
    expect(onCreated).not.toHaveBeenCalled();
    expect(Alert.alert).toHaveBeenCalled();
  });

  it("says the account's open to-do cap, not a failed save, when the API refuses for it", async () => {
    const { status, detail } = fixture.todo_limit;
    (api.createTodo as jest.Mock).mockRejectedValue(new ApiRequestError(status, JSON.stringify({ detail })));
    await act(async () => {
      render(<Probe todos={[]} />);
    });
    await act(async () => {
      await actions.handleCreateTodo("One more", null, jest.fn());
    });
    expect(JSON.stringify(jest.mocked(Alert.alert).mock.calls)).toContain("todos.error_limit");
  });

  it("says the cap when reopening a done to-do is refused for it", async () => {
    const { status, detail } = fixture.todo_limit;
    (api.updateTodo as jest.Mock).mockRejectedValue(new ApiRequestError(status, JSON.stringify({ detail })));
    const done = todo({ id: "done-1", content: "Done one", checked: true });
    await act(async () => {
      render(<Probe todos={[done]} />);
    });
    await act(async () => {
      await actions.handleToggle(done);
    });
    expect(JSON.stringify(jest.mocked(Alert.alert).mock.calls)).toContain("todos.error_limit");
  });

  it("says the to-do is already there when an edit would duplicate one", async () => {
    const { status, detail } = fixture.todo_duplicate;
    (api.updateTodo as jest.Mock).mockRejectedValue(new ApiRequestError(status, JSON.stringify({ detail })));
    const open = todo({ id: "open-1", content: "Gym" });
    await act(async () => {
      render(<Probe todos={[open]} />);
    });
    await act(async () => {
      actions.openTodoEditor(open);
    });
    await act(async () => {
      await actions.handleUpdateTodo(open, "Run", null, null);
    });
    const shown = JSON.stringify(jest.mocked(Alert.alert).mock.calls);
    expect(shown).toContain("todos.error_duplicate");
    expect(shown).not.toContain("todos.error_update");
  });

  it("sends a new to-do's checklist trimmed, blank lines dropped, and shows it at once", async () => {
    let finish!: (value: unknown) => void;
    (api.createTodo as jest.Mock).mockReturnValue(new Promise((resolve) => { finish = resolve; }));
    let rows: { subtasks?: unknown }[] = [];
    await act(async () => {
      render(<Probe todos={[]} />);
    });
    setTodos.mockImplementation((update: unknown) => {
      rows = typeof update === "function" ? (update as (r: unknown[]) => typeof rows)(rows) : (update as typeof rows);
    });
    let saving!: Promise<void>;
    await act(async () => {
      saving = actions.handleCreateTodo("Pack", null, jest.fn(), null, "General", [
        { key: "a", content: "  Sunscreen ", checked: false },
        { key: "b", content: "   ", checked: false },
        { key: "c", content: "Hat", checked: true },
      ]);
    });
    expect(api.createTodo).toHaveBeenCalledWith("tok", "Pack", "General", expect.objectContaining({
      subtasks: [{ content: "Sunscreen", checked: false }, { content: "Hat", checked: true }],
    }));
    expect(rows[0]?.subtasks).toEqual([
      { id: "pending-subtask-0", content: "Sunscreen", checked: false },
      { id: "pending-subtask-1", content: "Hat", checked: true },
    ]);
    await act(async () => {
      finish(todo({ id: "made-1", content: "Pack" }));
      await saving;
    });
    setTodos.mockReset();
  });

  it("an edit sends the whole checklist, ids kept; an edit without one leaves it out", async () => {
    const open = todo({ id: "open-1", content: "Pack" });
    (api.updateTodo as jest.Mock).mockResolvedValue(open);
    await act(async () => {
      render(<Probe todos={[open]} />);
    });
    await act(async () => {
      actions.openTodoEditor(open);
    });
    await act(async () => {
      await actions.handleUpdateTodo(open, "Pack", null, null, "General", false, [
        { key: "s1", id: "s1", content: "Sunscreen", checked: true },
        { key: "new", content: "Towel", checked: false },
      ]);
    });
    expect(api.updateTodo).toHaveBeenLastCalledWith("tok", "open-1", expect.objectContaining({
      subtasks: [{ id: "s1", content: "Sunscreen", checked: true }, { content: "Towel", checked: false }],
    }));
    await act(async () => {
      await actions.handleUpdateTodo(open, "Pack up", null, null);
    });
    expect(jest.mocked(api.updateTodo).mock.calls.at(-1)?.[2]).not.toHaveProperty("subtasks");
  });

  it("creates a plain to-do without a due date", async () => {
    const created = todo({ id: "plain-1", content: "Buy milk" });
    (api.createTodo as jest.Mock).mockResolvedValue(created);
    await act(async () => {
      render(<Probe todos={[]} />);
    });

    await act(async () => {
      await actions.handleCreateTodo("Buy milk", null, jest.fn());
    });

    expect(api.createTodo).toHaveBeenCalledWith("tok", "Buy milk", "General", {
      dueAt: null,
      dueHasTime: true,
      recurrenceRule: null,
      clientId: expect.stringMatching(/^create-/),
      subtasks: [],
    });
    const addUpdater = setTodos.mock.calls[0][0] as (prev: Todo[]) => Todo[];
    expect(addUpdater([])[0]).toMatchObject({ content: "Buy milk", due_at: null });
  });

  // Pre-launch review 2026-11-27: a create whose answer was lost, and Save tapped again,
  // made a second to-do. The retry is sent under the first one's id, which the server makes once.
  it("sends Save tapped again after a failed create under the same client id, and a new to-do under a new one", async () => {
    const clientIds = () => (api.createTodo as jest.Mock).mock.calls.map((call) => call[3].clientId);
    (api.createTodo as jest.Mock).mockRejectedValueOnce(new Error("lost"));
    (api.createTodo as jest.Mock).mockResolvedValue(todo({ id: "milk-1", content: "Buy milk" }));
    await act(async () => {
      render(<Probe todos={[]} />);
    });
    for (let save = 0; save < 2; save += 1) {
      await act(async () => {
        await actions.handleCreateTodo("Buy milk", null, jest.fn());
      });
    }
    // The same to-do again, after it was made: another to-do, another id.
    await act(async () => {
      await actions.handleCreateTodo("Buy milk", null, jest.fn());
    });
    const [first, retry, next] = clientIds();
    expect(retry).toBe(first);
    expect(next).not.toBe(first);
  });

  // Review of #2621, round 2: a create whose answer was lost held its id; the list then showed
  // the to-do, and a later to-do of the same words, from a new sheet, got the old one back.
  it("gives a new to-do's sheet its own client id, even after a lost answer", async () => {
    (api.createTodo as jest.Mock).mockRejectedValueOnce(new Error("lost"));
    (api.createTodo as jest.Mock).mockResolvedValue(todo({ id: "milk-2", content: "Buy milk" }));
    await act(async () => {
      render(<Probe todos={[]} />);
    });
    await act(async () => {
      await actions.handleCreateTodo("Buy milk", null, jest.fn());
    });
    await act(async () => {
      actions.startNewTodo();
    });
    await act(async () => {
      await actions.handleCreateTodo("Buy milk", null, jest.fn());
    });
    const [lost, fresh] = (api.createTodo as jest.Mock).mock.calls.map((call) => call[3].clientId);
    expect(fresh).not.toBe(lost);
  });

  it("sends a failed create saved again with other words under a new client id", async () => {
    (api.createTodo as jest.Mock).mockRejectedValueOnce(new Error("lost"));
    (api.createTodo as jest.Mock).mockResolvedValue(todo({ id: "tea-1", content: "Buy tea" }));
    await act(async () => {
      render(<Probe todos={[]} />);
    });
    await act(async () => {
      await actions.handleCreateTodo("Buy milk", null, jest.fn());
    });
    await act(async () => {
      await actions.handleCreateTodo("Buy tea", null, jest.fn());
    });
    const [first, second] = (api.createTodo as jest.Mock).mock.calls.map((call) => call[3].clientId);
    expect(second).not.toBe(first);
  });

  it("moves a due date immediately and rolls back on failure", async () => {
    (api.updateTodo as jest.Mock).mockRejectedValue(new Error("fail"));
    const existing = todo({
      id: "r1",
      content: "Package",
      due_at: "2026-08-23T18:00:00.000Z",
      notify_at: "2026-08-23T17:50:00.000Z",
    });
    await act(async () => {
      render(<Probe todos={[existing]} />);
    });

    await act(async () => {
      actions.openTodoEditor(existing);
    });
    expect(actions.editingTodo?.id).toBe("r1");
    await act(async () => {
      await actions.handleUpdateTodo(
        existing,
        "Package",
        timed(new Date("2026-08-25T18:00:00.000Z")),
        "weekly",
      );
    });

    expect(api.updateTodo).toHaveBeenCalledWith("tok", "r1", {
      content: "Package",
      topic: "General",
      due_at: "2026-08-25T18:00:00.000Z",
      due_has_time: true,
      recurrence_rule: "weekly",
    });

    const optimistic = setTodos.mock.calls[0][0] as (prev: Todo[]) => Todo[];
    expect(optimistic([existing])[0]?.due_at).not.toBe(existing.due_at);
    // The old time's alert does not stand for the new one: none until the server answers.
    expect(optimistic([existing])[0]?.notify_at).toBeNull();
    const rollback = setTodos.mock.calls.at(-1)?.[0] as (prev: Todo[]) => Todo[];
    expect(rollback(optimistic([existing]))).toEqual([existing]);
  });

  it("says the edit failed, not the date, when a renamed to-do does not save", async () => {
    (api.updateTodo as jest.Mock).mockRejectedValue(new Error("fail"));
    const existing = todo({ id: "r2", content: "Package" });
    await act(async () => {
      render(<Probe todos={[existing]} />);
    });
    await act(async () => {
      actions.openTodoEditor(existing);
    });
    await act(async () => {
      await actions.handleUpdateTodo(existing, "Parcel", null, null);
    });
    const shown = JSON.stringify(jest.mocked(Alert.alert).mock.calls);
    expect(shown).toContain("todos.error_update");
    expect(shown).not.toContain("todos.error_due");
  });

  it("keeps the reminder instant for an edit that leaves the time alone", async () => {
    const existing = todo({
      id: "r3",
      content: "Package",
      due_at: "2026-08-23T18:00:00.000Z",
      notify_at: "2026-08-23T17:50:00.000Z",
    });
    (api.updateTodo as jest.Mock).mockResolvedValue({ ...existing, content: "Parcel" });
    await act(async () => {
      render(<Probe todos={[existing]} />);
    });
    await act(async () => {
      actions.openTodoEditor(existing);
    });
    await act(async () => {
      await actions.handleUpdateTodo(existing, "Parcel", timed(new Date(existing.due_at!)), null);
    });
    const optimistic = setTodos.mock.calls[0][0] as (prev: Todo[]) => Todo[];
    expect(optimistic([existing])[0]).toMatchObject({ content: "Parcel", notify_at: existing.notify_at });
  });

  it("turns a dated reminder into a plain to-do", async () => {
    const existing = todo({
      id: "r2",
      content: "Package",
      due_at: "2026-08-23T18:00:00.000Z",
      recurrence_rule: "weekly",
    });
    (api.updateTodo as jest.Mock).mockResolvedValue({
      ...existing,
      due_at: null,
      recurrence_rule: null,
    });
    await act(async () => {
      render(<Probe todos={[existing]} />);
    });
    await act(async () => {
      actions.openTodoEditor(existing);
    });
    await act(async () => {
      await actions.handleUpdateTodo(existing, "Package", null, "weekly");
    });
    expect(api.updateTodo).toHaveBeenCalledWith("tok", "r2", {
      content: "Package",
      topic: "General",
      due_at: null,
      due_has_time: true,
      recurrence_rule: null,
    });
  });
});

describe("useTodosActions: a date alone", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    jest.spyOn(Alert, "alert").mockImplementation(() => {});
  });

  it("saves the day with no time and asks for no alerts", async () => {
    (api.createTodo as jest.Mock).mockResolvedValue(todo({ id: "s1", content: "Pay rent" }));
    await act(async () => {
      render(<Probe todos={[]} />);
    });
    const day = new Date(2026, 10, 10);
    await act(async () => {
      await actions.handleCreateTodo("Pay rent", { date: day, hasTime: false }, jest.fn());
    });
    expect(mockAllowAlerts).not.toHaveBeenCalled();
    expect(api.createTodo).toHaveBeenCalledWith("tok", "Pay rent", "General", {
      dueAt: "2026-11-10T00:00:00",
      dueHasTime: false,
      recurrenceRule: null,
      clientId: expect.stringMatching(/^create-/),
      subtasks: [],
    });
    const addUpdater = setTodos.mock.calls[0][0] as (prev: Todo[]) => Todo[];
    expect(addUpdater([])[0]).toMatchObject({ due_at: day.toISOString(), due_has_time: false, notify_at: null });
  });

  it("takes a time off: the day is sent with no time, and the old alert does not stand", async () => {
    const existing = todo({
      id: "r4",
      content: "Pay rent",
      due_at: new Date(2026, 10, 10, 9, 0).toISOString(),
      notify_at: new Date(2026, 10, 10, 8, 50).toISOString(),
    });
    (api.updateTodo as jest.Mock).mockResolvedValue({ ...existing, due_has_time: false, notify_at: null });
    await act(async () => {
      render(<Probe todos={[existing]} />);
    });
    await act(async () => {
      actions.openTodoEditor(existing);
    });
    await act(async () => {
      await actions.handleUpdateTodo(existing, "Pay rent", { date: new Date(2026, 10, 10), hasTime: false }, null);
    });
    expect(api.updateTodo).toHaveBeenCalledWith("tok", "r4", expect.objectContaining({
      due_at: "2026-11-10T00:00:00",
      due_has_time: false,
    }));
    const optimistic = setTodos.mock.calls[0][0] as (prev: Todo[]) => Todo[];
    expect(optimistic([existing])[0]).toMatchObject({ due_has_time: false, notify_at: null });
  });
});

describe("useTodosActions alerts", () => {
  const due = new Date("2026-08-24T18:00:00.000Z");
  const alertsOffDialog = () =>
    (Alert.alert as jest.Mock).mock.calls.find((call) => call[0] === "permissions.notifications_off");

  beforeEach(() => {
    jest.clearAllMocks();
    jest.spyOn(Alert, "alert").mockImplementation(() => {});
    (api.createTodo as jest.Mock).mockResolvedValue(todo({ id: "s1", content: "Call mom", due_at: due.toISOString() }));
  });

  it("asks for alerts before a dated reminder lands, and not for a plain to-do", async () => {
    const order: string[] = [];
    mockAllowAlerts.mockImplementationOnce(async () => {
      order.push("ask");
      return "on";
    });
    setTodos.mockImplementation(() => {
      order.push("rows");
    });
    await act(async () => {
      render(<Probe todos={[]} />);
    });
    await act(async () => {
      await actions.handleCreateTodo("Call mom", timed(due), jest.fn());
      await actions.handleCreateTodo("Buy milk", null, jest.fn());
    });
    expect(order[0]).toBe("ask");
    expect(mockAllowAlerts).toHaveBeenCalledTimes(1);
    expect(alertsOffDialog()).toBeUndefined();
    setTodos.mockReset();
  });

  it("tells a user who said no, with a way to Settings, and still saves", async () => {
    mockAllowAlerts.mockResolvedValue("off");
    const openSettings = jest.spyOn(Linking, "openSettings").mockResolvedValue(undefined);
    await act(async () => {
      render(<Probe todos={[]} />);
    });
    await act(async () => {
      await actions.handleCreateTodo("Call mom", timed(due), jest.fn());
    });
    expect(api.createTodo).toHaveBeenCalled();
    const dialog = alertsOffDialog();
    const open = (dialog?.[2] as { text: string; onPress: () => void }[]).find(
      (action) => action.text === "common.open_settings",
    );
    await act(async () => {
      open?.onPress();
    });
    expect(openSettings).toHaveBeenCalled();
  });

  it("where the phone may ask again, saves and offers its prompt instead of Settings", async () => {
    mockAllowAlerts.mockResolvedValue("askable");
    await act(async () => {
      render(<Probe todos={[]} />);
    });
    await act(async () => {
      await actions.handleCreateTodo("Call mom", timed(due), jest.fn());
    });
    expect(api.createTodo).toHaveBeenCalled();
    const actionsShown = alertsOffDialog()?.[2] as { text: string; onPress: () => void }[];
    await act(async () => { actionsShown.find((action) => action.text === "permissions.allow")?.onPress(); });
    expect(mockAskAgain).toHaveBeenCalledTimes(1);
  });

  it("does not tell again once told this session", async () => {
    mockAllowAlerts.mockResolvedValue("off");
    mockShouldTell.mockReturnValue(false);
    await act(async () => {
      render(<Probe todos={[]} />);
    });
    await act(async () => {
      await actions.handleCreateTodo("Call mom", timed(due), jest.fn());
    });
    expect(api.createTodo).toHaveBeenCalled();
    expect(alertsOffDialog()).toBeUndefined();
    mockShouldTell.mockReturnValue(true);
  });
});
