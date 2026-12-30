import { act, render } from "@testing-library/react-native";
import * as Reanimated from "react-native-reanimated";

import { LiveTalkOrb } from "@/features/speech/components/LiveTalkOrb";
import { lightTheme } from "@/lib/theme/colors";

jest.mock("@/lib/skiaAvailability", () => ({ isSkiaAvailable: () => true }));
jest.mock("expo-linear-gradient", () => {
  const { View } = jest.requireActual("react-native") as typeof import("react-native");
  return { LinearGradient: View };
});
let mockLowPower = false;
jest.mock("@/lib/power/lowPower", () => ({ useLowPower: () => mockLowPower }));
const drift = jest.spyOn(Reanimated, "withRepeat");

async function orb(reduceMotion = false) {
  const view = await render(<LiveTalkOrb theme={lightTheme} phase="recording" speaking={false} reduceMotion={reduceMotion} />);
  await act(async () => { await Promise.resolve(); });
  return view;
}

beforeEach(() => {
  mockLowPower = false;
  drift.mockClear();
});

it("draws the drifting colours where the build has Skia", async () => {
  const view = await orb();
  expect(await view.findByTestId("live-talk-orb-fluid")).toBeOnTheScreen();
  expect(drift).toHaveBeenCalledTimes(1);
});

it.each([
  ["with reduce motion on", true, false],
  ["while the phone saves power", false, true],
])("holds the colours still %s", async (_case, reduceMotion, lowPower) => {
  mockLowPower = lowPower;
  const view = await orb(reduceMotion);
  expect(await view.findByTestId("live-talk-orb-fluid")).toBeOnTheScreen();
  expect(drift).not.toHaveBeenCalled();
});
