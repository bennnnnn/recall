/**
 * `useLowPower` re-renders its component when the phone's power-saving mode changes, so a
 * looping figure stops looping (review of #3171: every caller's test mocked it).
 */
import { act, renderHook } from "@testing-library/react-native";

import { resetLowPowerForTest, useLowPower } from "@/lib/power/lowPower";

type PowerListener = (event: { lowPowerMode: boolean }) => void;
const mockListeners: PowerListener[] = [];

jest.mock("expo-modules-core", () => ({ requireOptionalNativeModule: () => ({}) }));
jest.mock("expo-battery", () => ({
  isLowPowerModeEnabledAsync: () => Promise.resolve(false),
  addLowPowerModeListener: (listener: PowerListener) => {
    mockListeners.push(listener);
    return { remove: () => undefined };
  },
}));
jest.mock("@/lib/foregroundRefresh", () => ({ onAppStateChange: () => () => undefined }));

afterEach(() => {
  resetLowPowerForTest();
  mockListeners.length = 0;
});

it("re-renders when the mode changes", async () => {
  const hook = await renderHook(() => useLowPower());
  await act(async () => {});
  expect(hook.result.current).toBe(false);
  await act(async () => mockListeners[0]({ lowPowerMode: true }));
  expect(hook.result.current).toBe(true);
  await act(async () => mockListeners[0]({ lowPowerMode: false }));
  expect(hook.result.current).toBe(false);
});
