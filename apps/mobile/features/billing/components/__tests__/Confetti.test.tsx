import { render } from "@testing-library/react-native";

import { Confetti } from "@/features/billing/components/Confetti";

// The confetti lays its pieces out from their index, so every render draws the same fall.

it("draws the same pieces every time, hidden from a screen reader", async () => {
  const first = await render(<Confetti />);
  const drawn = JSON.stringify(first.toJSON());
  const second = await render(<Confetti />);
  expect(JSON.stringify(second.toJSON())).toBe(drawn);
  const tree = first.toJSON() as { props: { accessibilityElementsHidden?: boolean }; children: unknown[] };
  expect(tree.props.accessibilityElementsHidden).toBe(true);
  expect(tree.children.length).toBe(48);
});
