import { createRef } from "react";
import { render } from "@testing-library/react-native";

import { TodosListMenu } from "@/features/todos/components/TodosListMenu";

type Item = { key: string; label: string; onPress: () => void; disabled?: boolean; destructive?: boolean };
let mockItems: (Item | "separator")[] = [];
jest.mock("@/ui/overlay/Menu", () => ({
  Menu: (props: { items: typeof mockItems }) => {
    mockItems = props.items;
    return null;
  },
}));

function item(key: string): Item {
  const found = mockItems.find((entry): entry is Item => entry !== "separator" && entry.key === key);
  if (!found) throw new Error(`no ${key} item`);
  return found;
}

// The views (All tasks, Not completed, Completed, Today) hid to-dos: Today opened on "Nothing
// due today" while undated ones existed. The list is one list; ⋯ selects, or clears the done ones.
it("offers Select tasks and Clear all done to-dos, and no view to switch to", async () => {
  const onSelect = jest.fn();
  const onClearDone = jest.fn();
  await render(
    <TodosListMenu visible anchorRef={createRef()} onSelect={onSelect} hasDone onClearDone={onClearDone} onClose={jest.fn()} />,
  );
  expect(mockItems.map((entry) => (entry === "separator" ? entry : entry.key))).toEqual(["select", "clear-done"]);
  item("select").onPress();
  expect(onSelect).toHaveBeenCalledTimes(1);
  expect(item("clear-done")).toMatchObject({ label: "todos.menu_clear_done", destructive: true, disabled: false });
  item("clear-done").onPress();
  expect(onClearDone).toHaveBeenCalledTimes(1);
});

it("greys out Clear all done to-dos with nothing done", async () => {
  await render(
    <TodosListMenu visible anchorRef={createRef()} onSelect={jest.fn()} hasDone={false} onClearDone={jest.fn()} onClose={jest.fn()} />,
  );
  expect(item("clear-done").disabled).toBe(true);
});
