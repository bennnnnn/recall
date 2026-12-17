import { act, fireEvent, render } from "@testing-library/react-native";

import { PlanBenefits } from "@/features/billing/components/PlanPicker";

it("expands the list in place and keeps every benefit readable", async () => {
  const screen = await render(<PlanBenefits more="See all" less="Show less" />);
  expect(screen.queryByText("upgrade.tool_scanner")).toBeNull();
  await act(() => fireEvent.press(screen.getByText("See all")));
  expect(screen.getByText("upgrade.in_both_plans")).toBeOnTheScreen();
  expect(screen.getByText("upgrade.tool_calculator").props.numberOfLines).toBeUndefined();
  expect(screen.getByText("upgrade.tool_scanner")).toBeOnTheScreen();
  await act(() => fireEvent.press(screen.getByText("Show less")));
  expect(screen.queryByText("upgrade.tool_scanner")).toBeNull();
});
