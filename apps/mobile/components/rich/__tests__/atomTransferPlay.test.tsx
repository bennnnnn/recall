import { act, fireEvent, render } from "@testing-library/react-native";

import { ChemistrySceneBlock } from "@/components/rich/ChemistrySceneBlock";
import fixture from "../../../../../docs/fixtures/chemistry_replies.json";

const mockReduceMotion = jest.fn<boolean | null, []>(() => false);
jest.mock("@/lib/theme/motion", () => ({
  ...jest.requireActual("@/lib/theme/motion"),
  useReduceMotionSetting: () => mockReduceMotion(),
}));

const content = fixture.replies.balance_ammonia.reply.split("```chem_scene\n")[1]!.split("```")[0]!;

/** The atoms stand still in their reactants until the student asks (owner, 2027-01-01). */
it.each([false, true])("plays only when tapped (Reduce Motion %s)", async (reduce) => {
  mockReduceMotion.mockReturnValue(reduce);
  const view = await render(<ChemistrySceneBlock content={content} />);
  await fireEvent(view.getByTestId("atom-transfer"), "layout", { nativeEvent: { layout: { width: 300 } } });
  await act(async () => {});
  expect(view.getByTestId("atom-transfer-play-symbol")).toBeOnTheScreen();
  expect(view.queryByTestId("atom-transfer-stop-symbol")).toBeNull();
  await fireEvent.press(view.getByTestId("atom-transfer-control"));
  expect(view.getByTestId("atom-transfer-stop-symbol")).toBeOnTheScreen();
  await fireEvent.press(view.getByTestId("atom-transfer-control"));
  expect(view.getByTestId("atom-transfer-play-symbol")).toBeOnTheScreen();
});
