import { act, fireEvent, render } from "@testing-library/react-native";

import { PlanBenefits } from "@/features/billing/components/PlanPicker";

it("expands the list in place and keeps every benefit readable", async () => {
  const screen = await render(<PlanBenefits more="See all" less="Show less" />);
  const labels = () => screen.getAllByText(/^(upgrade|settings)\./).map((label) => label.props.children);
  const preview = [
    "upgrade.benefit_chat", "upgrade.tool_scanner", "upgrade.tool_calculator",
    "upgrade.benefit_speed", "upgrade.benefit_documents",
  ];
  expect(labels()).toEqual(preview);
  await act(() => fireEvent.press(screen.getByText("See all")));
  expect(labels().slice(0, 6)).toEqual([...preview, "settings.web_search"]);
  expect(screen.queryByRole("header")).toBeNull();
  expect(screen.getByText("upgrade.tool_calculator").props.numberOfLines).toBeUndefined();
  expect(screen.getByText("upgrade.tool_scanner")).toBeOnTheScreen();
  await act(() => fireEvent.press(screen.getByText("Show less")));
  expect(labels()).toEqual(preview);
});
