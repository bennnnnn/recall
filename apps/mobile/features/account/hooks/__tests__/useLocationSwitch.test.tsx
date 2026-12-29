import { act, renderHook } from "@testing-library/react-native";

import { useLocationSwitch } from "@/features/account/hooks/useLocationSwitch";

const mockSave = jest.fn();
const mockGeo = jest.fn();
const mockPermissionOff = jest.fn();
const mockReportError = jest.fn();
const mockAlert = jest.fn();
let mockCurrent = true;

jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ user: { location_enabled: false } }) }));
jest.mock("@/features/account/components/settingsUi", () => ({ useSettingSave: () => mockSave }));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/hooks/useAccountViewOwner", () => ({
  useAccountViewOwner: () => ({ key: "k", isCurrent: () => mockCurrent }),
}));
jest.mock("@/lib/deviceLocation", () => ({ requestDeviceGeo: () => mockGeo() }));
jest.mock("@/lib/expoRuntime", () => ({ canUseDeviceLocation: () => true }));
jest.mock("@/lib/reportRecoverableError", () => ({
  reportRecoverableError: (...args: unknown[]) => mockReportError(...args),
}));
jest.mock("@/ui/overlay/dialogs", () => ({
  alertDialog: (...args: unknown[]) => mockAlert(...args),
}));
jest.mock("@/lib/permissionOff", () => ({ showPermissionOff: (...args: unknown[]) => mockPermissionOff(...args) }));

beforeEach(() => {
  jest.clearAllMocks();
  mockCurrent = true;
});

async function turnOn(result: unknown) {
  mockGeo.mockResolvedValue(result);
  const { result: hook } = await renderHook(() => useLocationSwitch());
  await act(async () => hook.current.toggle(true));
  return hook;
}

it("saves the place the phone gives", async () => {
  await turnOn({ status: "granted", geo: { label: "Lyon" } });
  expect(mockSave).toHaveBeenCalledWith({ location_enabled: true, location: "Lyon" });
  expect(mockPermissionOff).not.toHaveBeenCalled();
});

// A no is said in red, with a way to allow it (owner, 2026-12-29).
it("says Location is off after a no, and Allow asks the phone again", async () => {
  const hook = await turnOn({ status: "denied" });
  expect(mockPermissionOff).toHaveBeenCalledWith(null, "location", expect.any(Function));
  expect(hook.current.on).toBe(false);
  await act(async () => mockPermissionOff.mock.calls[0][2]());
  expect(mockGeo).toHaveBeenCalledTimes(2);
});

it("offers Settings only when the phone will not ask again", async () => {
  await turnOn({ status: "blocked" });
  expect(mockPermissionOff).toHaveBeenCalledWith(null, "location", null);
  expect(mockReportError).not.toHaveBeenCalled();
});

it.each([
  // Location off (a no to Android's "Turn on location") or a weak signal: try again won't help.
  [{ status: "no_fix" }, "settings.location_no_fix"],
  [{ status: "error" }, "settings.location_not_found"],
])("says no place was found for %p", async (result, key) => {
  await turnOn(result);
  expect(mockReportError).toHaveBeenCalledWith(null, key);
  expect(mockPermissionOff).not.toHaveBeenCalled();
});

it("still saves a place found after the visit ended, but says nothing else then", async () => {
  mockCurrent = false;
  await turnOn({ status: "granted", geo: { label: "Lyon" } });
  expect(mockSave).toHaveBeenCalledWith({ location_enabled: true, location: "Lyon" });
  jest.clearAllMocks();
  await turnOn({ status: "blocked" });
  await turnOn({ status: "no_fix" });
  expect(mockPermissionOff).not.toHaveBeenCalled();
  expect(mockReportError).not.toHaveBeenCalled();
});

it("turns Location on with a fix whose place name failed", async () => {
  await turnOn({ status: "granted", geo: { label: null, latitude: 45.76, longitude: 4.84 } });
  expect(mockSave).toHaveBeenCalledWith({ location_enabled: true });
  expect(mockReportError).not.toHaveBeenCalled();
});
