import { render } from "@testing-library/react-native";

import { TodosListHeader } from "@/features/todos/components/TodosListHeader";

// A failed read says what failed: no list at all, or a refresh over the to-dos still listed.
it.each([
  [false, "common.load_failed"],
  [true, "common.refresh_failed"],
])("words a failed read by whether to-dos are listed (listed: %s)", async (stale, key) => {
  const ui = await render(<TodosListHeader error stale={stale} onRetry={jest.fn()} showEmpty={false} />);
  expect(ui.getByText(key)).toBeTruthy();
  expect(ui.getByText("common.retry")).toBeTruthy();
});

it("says nothing over the list when the read worked", async () => {
  const ui = await render(<TodosListHeader error={false} stale onRetry={jest.fn()} showEmpty={false} />);
  expect(ui.queryByText(/common\.(load|refresh)_failed/)).toBeNull();
});
