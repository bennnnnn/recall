import { act, renderHook } from "@testing-library/react-native";
import { Platform } from "react-native";

import {
  ASK_AFTER_MS, askedAtSignUp, useSignUpNotificationAsk,
} from "@/features/notifications/hooks/useSignUpNotificationAsk";
import { requestNotificationPermission } from "@/features/notifications/model/pushNotifications";

jest.mock("expo-file-system/legacy", () => ({
  documentDirectory: "file:///docs/",
  getInfoAsync: jest.fn(async () => ({ exists: false })),
  readAsStringAsync: jest.fn(),
  writeAsStringAsync: jest.fn(async () => undefined),
  deleteAsync: jest.fn(async () => undefined),
}));
jest.mock("@/features/notifications/model/pushNotifications", () => ({ requestNotificationPermission: jest.fn() }));
const ask = jest.mocked(requestNotificationPermission);
const agreed = { ai_data_consent_at: "2026-12-27T00:00:00Z" };
type Props = { user: { ai_data_consent_at: string | null } | null; path: string };
const at = (initialProps: Props) =>
  renderHook(({ user, path }: Props) => useSignUpNotificationAsk(user, path), { initialProps });
const settle = () => act(async () => { await jest.advanceTimersByTimeAsync(ASK_AFTER_MS); });

beforeEach(async () => {
  jest.useFakeTimers();
  ask.mockReset().mockResolvedValue("granted");
  await askedAtSignUp.set(false);
});
afterEach(() => { jest.useRealTimers(); Platform.OS = "ios"; });

it.each(["granted", "declined"] as const)("asks once on an install, whatever the answer (%s)", async (answer) => {
  ask.mockResolvedValue(answer);
  const first = await at({ user: agreed, path: "/" });
  await settle();
  await first.unmount();
  await at({ user: agreed, path: "/" });
  await settle();
  expect(ask).toHaveBeenCalledTimes(1);
});

it("waits for the sign-in, the consent and the first screen", async () => {
  const view = await at({ user: null, path: "/login" });
  await settle();
  await view.rerender({ user: { ai_data_consent_at: null }, path: "/" });
  await settle();
  await view.rerender({ user: agreed, path: "/consent" });
  await settle();
  expect(ask).not.toHaveBeenCalled();
  await view.rerender({ user: agreed, path: "/" });
  await settle();
  expect(ask).toHaveBeenCalledTimes(1);
});

it("does not cover a screen opened before the prompt was due", async () => {
  const view = await at({ user: agreed, path: "/" });
  await view.rerender({ user: agreed, path: "/settings" });
  await settle();
  expect(ask).not.toHaveBeenCalled();
});

it("asks again next time when the prompt never got an answer", async () => {
  ask.mockRejectedValueOnce(new Error("closed"));
  const first = await at({ user: agreed, path: "/" });
  await settle();
  await first.unmount();
  await at({ user: agreed, path: "/" });
  await settle();
  expect(ask).toHaveBeenCalledTimes(2);
});

it("asks nothing on the web", async () => {
  Platform.OS = "web";
  await at({ user: agreed, path: "/" });
  await settle();
  expect(ask).not.toHaveBeenCalled();
});
