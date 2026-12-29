import { Alert, Linking } from "react-native";

import type { ActionFeedbackAction, ActionFeedbackApi } from "@/contexts/actionFeedbackCore";
import en from "@/lib/i18n/en.json";
import { showPermissionOff } from "@/lib/permissionOff";

jest.mock("i18next", () => ({ __esModule: true, default: { t: (key: string) => key }, t: (key: string) => key }));

const error = jest.fn<void, [string, { action: ActionFeedbackAction }]>();
const feedback = { error } as unknown as ActionFeedbackApi;
const action = () => error.mock.calls.at(-1)![1].action;
let open: jest.SpyInstance;
beforeEach(() => {
  error.mockClear();
  open = jest.spyOn(Linking, "openSettings").mockResolvedValue(undefined);
});
afterEach(() => jest.restoreAllMocks());

it.each(["microphone", "location", "notifications"] as const)("says %s is off, in red and its own words", (permission) => {
  showPermissionOff(feedback, permission, null);
  const key = `permissions.${permission}_off`;
  expect(error).toHaveBeenCalledWith(key, expect.anything());
  expect((en as Record<string, string>)[key]).toMatch(/off$/);
});

it("asks the phone again where the phone still shows its prompt", () => {
  const again = jest.fn();
  showPermissionOff(feedback, "microphone", again);
  expect(action().label).toBe("permissions.allow");
  action().onPress();
  expect(again).toHaveBeenCalledTimes(1);
  expect(open).not.toHaveBeenCalled();
});

it("opens the phone's Settings only on a tap, where nothing else can allow it", () => {
  showPermissionOff(feedback, "location", null);
  expect(action().label).toBe("common.open_settings");
  expect(open).not.toHaveBeenCalled();
  action().onPress();
  expect(open).toHaveBeenCalledTimes(1);
});

it("says so when Settings cannot open", async () => {
  open.mockRejectedValueOnce(new Error("no settings"));
  jest.spyOn(console, "warn").mockImplementation(() => undefined);
  const alert = jest.spyOn(Alert, "alert").mockImplementation(() => undefined);
  showPermissionOff(feedback, "location", null);
  action().onPress();
  await new Promise<void>((resolve) => setImmediate(resolve));
  expect(alert).toHaveBeenCalledWith("common.open_settings_failed");
});
