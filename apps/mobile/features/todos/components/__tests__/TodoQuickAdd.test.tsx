import type { ReactNode } from "react";
import { StyleSheet } from "react-native";
import { fireEvent, render } from "@testing-library/react-native";

import { TodoQuickAdd } from "@/features/todos/components/TodoQuickAdd";

jest.mock("@/lib/i18n", () => ({
  __esModule: true,
  default: { t: (key: string) => key },
  ensureLocale: jest.fn(),
}));
jest.mock("@/lib/theme/reduceMotion", () => ({ useReduceMotion: () => false }));
jest.mock("@/lib/haptics", () => ({ tap: jest.fn(), selection: jest.fn() }));
jest.mock("react-native-safe-area-context", () => ({ useSafeAreaInsets: () => ({ top: 0, bottom: 34, left: 0, right: 0 }) }));
jest.mock("@/ui/overlay/Sheet", () => {
  const { View } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    Sheet: ({ children, overlay, visible }: { children: ReactNode; overlay?: ReactNode; visible: boolean }) =>
      (visible ? <View>{children}{overlay}</View> : null),
  };
});

function draw(onSave = jest.fn()) {
  return render(<TodoQuickAdd visible saving={false} todos={[]} onClose={jest.fn()} onSave={onSave} />);
}

describe("TodoQuickAdd", () => {
  it("opens on the words, with Send off until there are some", async () => {
    const ui = await draw();
    const input = ui.getByTestId("todo-quick-add-input");
    expect(input.props.autoFocus).toBe(true);
    expect(ui.getByTestId("todo-quick-add-send").props.accessibilityState).toMatchObject({ disabled: true });
    await fireEvent.changeText(input, "Buy milk");
    expect(ui.getByTestId("todo-quick-add-send").props.accessibilityState).toMatchObject({ disabled: false });
  });

  it("Send saves the words alone: no date, repeat, category or checklist", async () => {
    const onSave = jest.fn();
    const ui = await draw(onSave);
    await fireEvent.changeText(ui.getByTestId("todo-quick-add-input"), "Buy milk");
    await fireEvent.press(ui.getByTestId("todo-quick-add-send"));
    expect(onSave).toHaveBeenCalledWith("Buy milk", null, null, "General", []);
  });

  it("Return in the words saves too", async () => {
    const onSave = jest.fn();
    const ui = await draw(onSave);
    await fireEvent.changeText(ui.getByTestId("todo-quick-add-input"), "Call Mom");
    await fireEvent(ui.getByTestId("todo-quick-add-input"), "submitEditing");
    expect(onSave).toHaveBeenCalledWith("Call Mom", null, null, "General", []);
  });

  it("a sub-task line comes from its button, and Return in one starts the next", async () => {
    const onSave = jest.fn();
    const ui = await draw(onSave);
    await fireEvent.changeText(ui.getByTestId("todo-quick-add-input"), "Pack");
    await fireEvent.press(ui.getByTestId("todo-quick-add-subtask"));
    const first = ui.getByLabelText("todos.subtask_placeholder");
    await fireEvent.changeText(first, "Sunscreen");
    await fireEvent(first, "submitEditing");
    const lines = ui.getAllByLabelText("todos.subtask_placeholder");
    expect(lines).toHaveLength(2);
    await fireEvent.changeText(lines[1]!, "Hat");
    await fireEvent.press(ui.getByTestId("todo-quick-add-send"));
    expect(onSave).toHaveBeenCalledWith("Pack", null, null, "General", [
      expect.objectContaining({ content: "Sunscreen", checked: false }),
      expect.objectContaining({ content: "Hat", checked: false }),
    ]);
  });

  it("keeps the checklist in a short window that scrolls, under the words", async () => {
    const ui = await draw();
    await fireEvent.press(ui.getByTestId("todo-quick-add-subtask"));
    const window = StyleSheet.flatten(ui.getByTestId("todo-quick-add-subtasks").props.style);
    expect(window.maxHeight).toBeGreaterThan(0);
    expect(window.maxHeight).toBeLessThan(260);
  });

  it("a sub-task line can be taken off again", async () => {
    const ui = await draw();
    await fireEvent.press(ui.getByTestId("todo-quick-add-subtask"));
    expect(ui.getAllByLabelText("todos.subtask_placeholder")).toHaveLength(1);
    await fireEvent.press(ui.getByLabelText("todos.subtask_remove"));
    expect(ui.queryAllByLabelText("todos.subtask_placeholder")).toHaveLength(0);
  });

  it("a category chip names the category picked, a new one included", async () => {
    const onSave = jest.fn();
    const ui = await draw(onSave);
    await fireEvent.changeText(ui.getByTestId("todo-quick-add-input"), "Call Mom");
    await fireEvent.press(ui.getByLabelText("todos.category_label"));
    await fireEvent.press(ui.getByLabelText("todos.category_work"));
    expect(ui.getByLabelText("todos.category_work")).toBeTruthy();
    await fireEvent.press(ui.getByLabelText("todos.category_work"));
    await fireEvent.press(ui.getByLabelText("todos.category_new"));
    await fireEvent.changeText(ui.getByLabelText("todos.category_placeholder"), "School");
    await fireEvent(ui.getByLabelText("todos.category_placeholder"), "submitEditing");
    await fireEvent.press(ui.getByTestId("todo-quick-add-send"));
    expect(onSave).toHaveBeenCalledWith("Call Mom", null, null, "School", []);
  });

  it("saves with a tick, and lights the sub-task button once a line is there", async () => {
    const ui = await draw();
    const send = ui.getByTestId("todo-quick-add-send");
    expect(send.queryAll((node) => node.props.name === "check").length).toBeGreaterThan(0);
    expect(send.queryAll((node) => node.props.name === "arrow-up")).toHaveLength(0);
    const lit = () => StyleSheet.flatten(ui.getByTestId("todo-quick-add-subtask").props.style).backgroundColor;
    expect(lit()).toBeUndefined();
    await fireEvent.press(ui.getByTestId("todo-quick-add-subtask"));
    expect(lit()).toBeDefined();
  });

  it("names no date on its button, only says one is set; the icon holds today's date", async () => {
    const ui = await draw();
    expect(ui.queryByText("todos.date_label")).toBeNull();
    expect(ui.getByTestId("todo-quick-add-day", { includeHiddenElements: true })).toHaveTextContent(String(new Date().getDate()));
    expect(ui.getByTestId("todo-quick-add-when").props.accessibilityLabel).toBe("todos.date_label");
  });

  it("keeps every chip in one row, with nothing to scroll", async () => {
    const ui = await draw();
    const root = ui.root;
    if (!root) throw new Error("nothing drawn");
    expect(root.queryAll((node) => node.props.horizontal === true)).toHaveLength(0);
  });
});
