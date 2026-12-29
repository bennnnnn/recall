import { act, render, screen } from "@testing-library/react-native";

import { AskScene, CalculatorScene, ScanScene } from "@/features/tour/components/scenes";

/** What the scene drew, in order: a draft, or a scanner page. */
const mockDrawn: string[] = [];
jest.mock("@/contexts/AuthContext", () => ({ useAuthToken: () => "token", useAuthOptional: () => null }));
jest.mock("@/features/chat/components/tour/TourComposer", () => {
  const { Text } = jest.requireActual("react-native");
  return { TourComposer: ({ input }: { input: string }) => { mockDrawn.push(input); return <Text testID="draft">{input}</Text>; } };
});
jest.mock("@/features/scanner/components/tour/TourScanner", () => {
  const { Text } = jest.requireActual("react-native");
  return { TourScanner: ({ phase }: { phase: string }) => { mockDrawn.push(`scanner ${phase}`); return <Text>{`scanner ${phase}`}</Text>; } };
});
jest.mock("@/features/chat/components/tour/TourChat", () => {
  const { Text } = jest.requireActual("react-native");
  return { TourChat: ({ sent, reply }: { sent: string; reply: string }) => <Text testID="chat">{`${sent}|${reply}`}</Text> };
});

const stage = { width: 390, height: 780, insets: { top: 0, right: 0, bottom: 34, left: 0 } };
/** Each step starts the next one's timer in an effect, so time passes in small pieces. */
async function pass(ms: number) {
  for (let gone = 0; gone < ms; gone += 20) await act(async () => void (await jest.advanceTimersByTimeAsync(20)));
}

beforeEach(() => {
  jest.useFakeTimers();
  mockDrawn.length = 0;
});
afterEach(() => jest.useRealTimers());

it("types the equation on the calculator's own keys, then goes on", async () => {
  const onDone = jest.fn();
  await render(<CalculatorScene stage={stage} playing instant={false} onDone={onDone} />);
  await pass(11_000);
  expect(String(screen.getByTestId("draft").props.children).replace(/[\s$]/g, "")).toBe("3x+5=20");
  await pass(6_000);
  expect(onDone).toHaveBeenCalledTimes(1);
});

it("types the question, sends it and shows its reply", async () => {
  await render(<AskScene stage={stage} playing instant={false} onDone={() => {}} />);
  await pass(1_200);
  expect(screen.getByTestId("draft").props.children).toMatch(/^How/);
  expect(screen.queryByTestId("chat")).toBeNull();
  await pass(12_000);
  expect(screen.getByTestId("chat").props.children).toMatch(/^How to become smart\?\|Becoming smarter/);
  expect(screen.getByTestId("draft").props.children).toBe("");
});

it("opens the scanner, sends the photo and ends on the answer, at once under Reduce Motion", async () => {
  const onDone = jest.fn();
  await render(<ScanScene stage={stage} playing instant onDone={onDone} />);
  await pass(500);
  expect(screen.getByTestId("chat").props.children).toMatch(/x = 9/);
  // Reduce Motion and a screen reader go on by Next alone.
  await pass(10_000);
  expect(onDone).not.toHaveBeenCalled();
});

const plain = (draft: string) => draft.replace(/[\s$]/g, "");
it.each([
  ["scan", ScanScene, [""]],
  ["calculator", CalculatorScene, ["", "3x+5=20"]],
  ["ask", AskScene, [""]],
] as const)("draws the %s scene's end and nothing between under Reduce Motion", async (_name, Scene, drawn) => {
  await render(<Scene stage={stage} playing instant onDone={() => {}} />);
  await pass(500);
  expect([...new Set(mockDrawn.map(plain))]).toEqual(drawn);
});
