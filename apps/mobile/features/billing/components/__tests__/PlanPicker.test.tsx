import { act, fireEvent, render } from "@testing-library/react-native";

import { PlanBenefits } from "@/features/billing/components/PlanPicker";

it("expands the list in place and keeps every benefit readable", async () => {
  const features = ["Unlimited chat", "More searches", "More images", "More document uploads"];
  const screen = await render(<PlanBenefits features={features} more="See all" less="Show less" />);
  expect(screen.queryByText(features[3]!)).toBeNull();
  await act(() => fireEvent.press(screen.getByText("See all")));
  for (const feature of features) {
    expect(screen.getByText(feature).props.numberOfLines).toBeUndefined();
  }
  await act(() => fireEvent.press(screen.getByText("Show less")));
  expect(screen.queryByText(features[3]!)).toBeNull();
});
