import { createRef, type ReactNode } from "react";
import { act, fireEvent, render } from "@testing-library/react-native";

import { fakeAndroidBack } from "@/components/__tests__/support/androidBack";
import { TodoEditorSheet, type TodoEditorHandle } from "@/features/todos/components/TodoEditorSheet";
import { useAndroidBack } from "@/ui/overlay/useAndroidBack";

jest.mock("@/lib/i18n", () => ({
  __esModule: true,
  default: { t: (key: string) => key },
  ensureLocale: jest.fn(),
}));

jest.mock("@/lib/theme/reduceMotion", () => ({
  useReduceMotion: () => false,
}));

jest.mock("@/lib/haptics", () => ({
  tap: jest.fn(),
  selection: jest.fn(),
}));
// The detail page asks the server for Remind at; signed out here, it asks nothing.
jest.mock("@/contexts/AuthContext", () => ({ useAuthOptional: () => null }));
jest.mock("@/lib/api", () => ({ api: { previewReminder: jest.fn() } }));

jest.mock("@/ui/overlay/Sheet", () => {
  const { View } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    Sheet: ({
      children,
      overlay,
      visible,
    }: {
      children: ReactNode;
      overlay?: ReactNode;
      visible: boolean;
    }) => (visible ? <View>{children}{overlay}</View> : null),
  };
});

describe("TodoEditorSheet", () => {
  it("leaves on Android Back with one listener however much is typed, and saves what changed", async () => {
    const back = fakeAndroidBack();
    const onSave = jest.fn();
    const ui = await render(
      <TodoEditorSheet visible saving={false} todos={[]} onClose={jest.fn()} onSave={onSave} />,
    );
    await fireEvent.changeText(ui.getByPlaceholderText("todos.todo_placeholder"), "Buy");
    await fireEvent.changeText(ui.getByPlaceholderText("todos.todo_placeholder"), "Buy milk");
    expect(back.listening()).toBe(1);
    await act(async () => {
      expect(back.press()).toBe(true);
    });
    expect(onSave).toHaveBeenCalledWith("Buy milk", null, null, "General", []);
    jest.restoreAllMocks();
  });

  it("keeps its Back listener where it was added while typing, so a later one answers Back first", async () => {
    const back = fakeAndroidBack();
    const onSave = jest.fn();
    const laterBack = jest.fn();
    /** Something opened over the editor after it, as a picker or the drawer is. */
    function Later({ open }: { open: boolean }) {
      useAndroidBack(open, laterBack);
      return null;
    }
    const page = (later: boolean) => (
      <>
        <TodoEditorSheet visible saving={false} todos={[]} onClose={jest.fn()} onSave={onSave} />
        <Later open={later} />
      </>
    );
    const ui = await render(page(false));
    await ui.rerender(page(true));
    await fireEvent.changeText(ui.getByPlaceholderText("todos.todo_placeholder"), "Buy milk");
    await act(async () => {
      expect(back.press()).toBe(true);
    });
    expect(laterBack).toHaveBeenCalledTimes(1);
    expect(onSave).not.toHaveBeenCalled();
    jest.restoreAllMocks();
  });

  it("picks one repeat type from a popup list, from the page's Repeat line", async () => {
    const { getByLabelText, queryByLabelText } = await render(
      <TodoEditorSheet
        visible
        saving={false}
        todos={[]}
        onClose={jest.fn()}
        onSave={jest.fn()}
      />,
    );

    // The page's own Repeat line, its choices in a popup.
    const field = getByLabelText("todos.repeat_label, todos.repeat_none");
    expect(queryByLabelText("todos.repeat_weekly")).toBeNull();

    await fireEvent.press(field);
    expect(getByLabelText("todos.repeat_weekly").props.accessibilityRole).toBe("radio");

    await fireEvent.press(getByLabelText("todos.repeat_weekly"));
    expect(getByLabelText("todos.repeat_label, todos.repeat_weekly")).toBeTruthy();
    expect(queryByLabelText("todos.repeat_monthly")).toBeNull();
  });

  it("ticks, adds and removes sub-tasks, and saves the checklist on leaving", async () => {
    const onSave = jest.fn();
    const saved = {
      id: "t1", content: "Pack", topic: "General", checked: false, due_at: null, sort_order: null,
      chat_id: null, created_at: "2026-11-01", updated_at: "2026-11-01", notify_at: null,
      subtasks: [{ id: "s1", content: "Sunscreen", checked: false }, { id: "s2", content: "Hat", checked: false }],
    };
    const ref = createRef<TodoEditorHandle>();
    const ui = await render(
      <TodoEditorSheet ref={ref} visible saving={false} todos={[]} editTodo={saved} onClose={jest.fn()} onSave={onSave} />,
    );
    await fireEvent.press(ui.getByRole("checkbox", { name: "Sunscreen" }));
    await fireEvent.press(ui.getAllByLabelText("todos.subtask_remove")[1]!);
    await fireEvent.press(ui.getByTestId("todo-add-subtask"));
    const lines = ui.getAllByLabelText("todos.subtask_placeholder");
    await fireEvent.changeText(lines[lines.length - 1]!, "Towel");
    await act(async () => ref.current?.leave());
    expect(onSave).toHaveBeenCalledWith("Pack", null, null, "General", [
      { key: "s1", id: "s1", content: "Sunscreen", checked: true },
      expect.objectContaining({ content: "Towel", checked: false }),
    ]);
  });

  it("a saved sub-task's tick saves at once, and leaves nothing to save on leaving", async () => {
    const onSave = jest.fn();
    const onClose = jest.fn();
    const onToggleSubtask = jest.fn();
    const saved = {
      id: "t1", content: "Pack", topic: "General", checked: false, due_at: null, sort_order: null,
      chat_id: null, created_at: "2026-11-01", updated_at: "2026-11-01", notify_at: null,
      subtasks: [{ id: "s1", content: "Sunscreen", checked: false }],
    };
    const ref = createRef<TodoEditorHandle>();
    const page = (live: typeof saved) => (
      <TodoEditorSheet ref={ref} visible saving={false} todos={[]} editTodo={saved} savedTodo={live}
        onToggleSubtask={onToggleSubtask} onClose={onClose} onSave={onSave} />
    );
    const ui = await render(page(saved));
    await fireEvent.press(ui.getByRole("checkbox", { name: "Sunscreen" }));
    expect(onToggleSubtask).toHaveBeenCalledWith("s1");
    expect(ui.getByRole("checkbox", { name: "Sunscreen" }).props.accessibilityState).toMatchObject({ checked: true });
    // The list's row now has the tick (the action ticked it there): nothing is left to save.
    await ui.rerender(page({ ...saved, subtasks: [{ id: "s1", content: "Sunscreen", checked: true }] }));
    await act(async () => ref.current?.leave());
    expect(onSave).not.toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });

  it("leaving with the checklist as it was saves nothing", async () => {
    const onSave = jest.fn();
    const onClose = jest.fn();
    const saved = {
      id: "t1", content: "Pack", topic: "General", checked: false, due_at: null, sort_order: null,
      chat_id: null, created_at: "2026-11-01", updated_at: "2026-11-01", notify_at: null,
      subtasks: [{ id: "s1", content: "Sunscreen", checked: false }],
    };
    const ref = createRef<TodoEditorHandle>();
    await render(
      <TodoEditorSheet ref={ref} visible saving={false} todos={[]} editTodo={saved} onClose={onClose} onSave={onSave} />,
    );
    await act(async () => ref.current?.leave());
    expect(onSave).not.toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });
});
