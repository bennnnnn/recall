import { render } from "@testing-library/react-native";

import { ArithmeticWorkBlock } from "@/components/rich/ArithmeticWorkBlock";

const base = {
  type: "probability_tree", answer: "3/10", speech: "Two draws without replacement.",
};

async function draw(branches: unknown) {
  return render(<ArithmeticWorkBlock content={JSON.stringify({ ...base, branches })} />);
}

it("shows the conditional factor and joint probability passed by the server", async () => {
  const screen = await draw([
    { label: "red", probability: "\\frac{3}{5}", children: [
      { label: "red, red", conditional: "\\frac{1}{2}", probability: "\\frac{3}{10}", selected: true },
      { label: "red, green", conditional: "1/2", probability: "3/10" },
    ] },
    { label: "green", probability: "2/5", children: [
      { label: "green, red", conditional: "3/4", probability: "3/10" },
      { label: "green, green", conditional: "1/4", probability: "1/10" },
    ] },
  ]);
  expect(screen.getByTestId("probability-tree")).toBeOnTheScreen();
  expect(screen.getByLabelText("red, red, 3/5 × 1/2 = 3/10")).toBeOnTheScreen();
  expect(screen.getByText("2/5 × 1/4 = 1/10")).toBeOnTheScreen();
});

it("keeps joint probabilities in older saved trees without inventing factors", async () => {
  const screen = await draw(["heads", "tails"].map((first) => ({
    label: first, probability: "1/2", children: ["heads", "tails"].map((second) => ({
      label: [first, second].join(", "), probability: "1/4", children: [],
    })),
  })));
  expect(screen.getAllByText("1/4")).toHaveLength(4);
  expect(screen.queryByText(/×/)).toBeNull();
});

it("preserves readable speech when a saved branch is invalid", async () => {
  const screen = await draw([{ label: "red", probability: "1/2" }, null]);
  expect(screen.getByText(base.speech)).toBeOnTheScreen();
});
