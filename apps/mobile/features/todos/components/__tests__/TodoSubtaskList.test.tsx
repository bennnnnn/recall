import { useState } from "react";
import { fireEvent, render } from "@testing-library/react-native";

import { TodoSubtaskList } from "@/features/todos/components/TodoSubtaskList";
import type { SubtaskDraft } from "@/features/todos/model/subtasks";

jest.mock("@/lib/haptics", () => ({ selection: jest.fn() }));

function Probe({ start }: { start: SubtaskDraft[] }) {
  const [items, setItems] = useState(start);
  return <TodoSubtaskList items={items} onChange={setItems} />;
}

it("Return on a line with words starts the next one", async () => {
  const ui = await render(<Probe start={[{ key: "a", content: "Sunscreen", checked: false }]} />);
  await fireEvent(ui.getAllByLabelText("todos.subtask_placeholder")[0]!, "submitEditing");
  expect(ui.getAllByLabelText("todos.subtask_placeholder")).toHaveLength(2);
});

it("Return on a blank line starts no other", async () => {
  const ui = await render(<Probe start={[{ key: "a", content: "  ", checked: false }]} />);
  await fireEvent(ui.getAllByLabelText("todos.subtask_placeholder")[0]!, "submitEditing");
  expect(ui.getAllByLabelText("todos.subtask_placeholder")).toHaveLength(1);
});
