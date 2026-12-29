import { act, renderHook } from "@testing-library/react-native";
import { Platform } from "react-native";

import {
  resetSignUpAskForTest, useSignUpNotificationAsk,
} from "@/features/notifications/hooks/useSignUpNotificationAsk";
import { requestNotificationPermission } from "@/features/notifications/model/pushNotifications";

jest.mock("expo-file-system/legacy", () => ({
  documentDirectory: "file:///docs/",
  getInfoAsync: jest.fn(async () => ({ exists: false })),
  readAsStringAsync: jest.fn(),
  writeAsStringAsync: jest.fn(async () => undefined),
  deleteAsync: jest.fn(async () => undefined),
}));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));
jest.mock("@/features/notifications/model/pushNotifications", () => ({ requestNotificationPermission: jest.fn() }));
let mockCovered = false;
jest.mock("@/ui/overlay/fullScreenOpen", () => ({ useFullScreenOpen: () => mockCovered }));
/** A screen settles before the prompt covers it. */
const ASK_AFTER_MS = 800;
const ask = jest.mocked(requestNotificationPermission);
type Props = { ready: boolean; path: string };
const at = (initialProps: Props) =>
  renderHook(({ ready, path }: Props) => useSignUpNotificationAsk(ready, path), { initialProps });
const settle = () => act(async () => { await jest.advanceTimersByTimeAsync(ASK_AFTER_MS); });

beforeEach(async () => {
  jest.useFakeTimers();
  ask.mockReset().mockResolvedValue("granted");
  await resetSignUpAskForTest();
});
afterEach(() => { jest.useRealTimers(); Platform.OS = "ios"; });

it.each(["granted", "declined"] as const)("asks once on an install, whatever the answer (%s)", async (answer) => {
  ask.mockResolvedValue(answer);
  const first = await at({ ready: true, path: "/" });
  await settle();
  await first.unmount();
  await at({ ready: true, path: "/" });
  await settle();
  expect(ask).toHaveBeenCalledTimes(1);
});

it("waits for the sign-in, the consent and the first screen", async () => {
  const view = await at({ ready: false, path: "/login" });
  await settle();
  await view.rerender({ ready: false, path: "/" });
  await settle();
  await view.rerender({ ready: true, path: "/consent" });
  await settle();
  expect(ask).not.toHaveBeenCalled();
  await view.rerender({ ready: true, path: "/" });
  await settle();
  expect(ask).toHaveBeenCalledTimes(1);
});

it("does not cover a screen opened before the prompt was due", async () => {
  const view = await at({ ready: true, path: "/" });
  await view.rerender({ ready: true, path: "/settings" });
  await settle();
  expect(ask).not.toHaveBeenCalled();
});

it("asks again next time when the prompt never got an answer", async () => {
  ask.mockRejectedValueOnce(new Error("closed"));
  const first = await at({ ready: true, path: "/" });
  await settle();
  await first.unmount();
  await at({ ready: true, path: "/" });
  await settle();
  expect(ask).toHaveBeenCalledTimes(2);
});

it("waits for a page over the first screen to close", async () => {
  mockCovered = true;
  const view = await at({ ready: true, path: "/" });
  await settle();
  expect(ask).not.toHaveBeenCalled();
  mockCovered = false;
  await view.rerender({ ready: true, path: "/" });
  await settle();
  expect(ask).toHaveBeenCalledTimes(1);
});

it("asks nothing on the web", async () => {
  Platform.OS = "web";
  await at({ ready: true, path: "/" });
  await settle();
  expect(ask).not.toHaveBeenCalled();
});
