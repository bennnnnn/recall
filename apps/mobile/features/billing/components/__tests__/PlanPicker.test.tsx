import { act, fireEvent, render } from "@testing-library/react-native";

import { PlanBenefits } from "@/features/billing/components/PlanPicker";

it("expands the list in place and keeps every benefit readable", async () => {
  const screen = await render(<PlanBenefits more="See all" less="Show less" />);
  expect(screen.getAllByText(/^(upgrade\.(benefit_chat|tool_scanner|tool_calculator)|settings\.web_search)$/).map((label) => label.props.children)).toEqual([
    "upgrade.benefit_chat", "upgrade.tool_scanner", "upgrade.tool_calculator",
  ]);
  await act(() => fireEvent.press(screen.getByText("See all")));
  expect(screen.getAllByText(/^(upgrade\.(benefit_chat|tool_scanner|tool_calculator|benefit_speed|benefit_documents|benefit_scan_question)|settings\.web_search)$/).map((label) => label.props.children)).toEqual([
    "upgrade.benefit_chat", "upgrade.tool_scanner", "upgrade.tool_calculator", "upgrade.benefit_speed",
    "upgrade.benefit_documents", "upgrade.benefit_scan_question", "settings.web_search",
  ]);
  expect(screen.queryByRole("header")).toBeNull();
  expect(screen.getByText("upgrade.tool_calculator").props.numberOfLines).toBeUndefined();
  expect(screen.getByText("upgrade.tool_scanner")).toBeOnTheScreen();
  await act(() => fireEvent.press(screen.getByText("Show less")));
  expect(screen.queryByText("settings.web_search")).toBeNull();
  expect(screen.getByText("upgrade.tool_scanner")).toBeOnTheScreen();
});
