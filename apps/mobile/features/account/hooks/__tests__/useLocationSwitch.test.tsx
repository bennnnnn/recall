import { act, renderHook } from "@testing-library/react-native";

import { useLocationSwitch } from "@/features/account/hooks/useLocationSwitch";

const mockSave = jest.fn();
const mockGeo = jest.fn();
const mockOfferSettings = jest.fn();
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
  offerSettings: (...args: unknown[]) => mockOfferSettings(...args),
}));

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
  expect(mockOfferSettings).not.toHaveBeenCalled();
});

// A "Don't Allow" on the phone's own prompt is an answer: nothing follows it (owner, 2026-12-19).
it("says nothing after a no on the phone's own prompt", async () => {
  const hook = await turnOn({ status: "denied" });
  expect(mockOfferSettings).not.toHaveBeenCalled();
  expect(mockReportError).not.toHaveBeenCalled();
  expect(mockAlert).not.toHaveBeenCalled();
  expect(hook.current.on).toBe(false);
});

it("offers Settings only when the phone will not ask again", async () => {
  await turnOn({ status: "blocked" });
  expect(mockOfferSettings).toHaveBeenCalledWith("location");
  expect(mockReportError).not.toHaveBeenCalled();
});

it.each([
  // Location off (a no to Android's "Turn on location") or a weak signal: try again won't help.
  [{ status: "no_fix" }, "settings.location_no_fix"],
  [{ status: "error" }, "settings.location_not_found"],
])("says no place was found for %p", async (result, key) => {
  await turnOn(result);
  expect(mockReportError).toHaveBeenCalledWith(null, key);
  expect(mockOfferSettings).not.toHaveBeenCalled();
});

it("still saves a place found after the visit ended, but says nothing else then", async () => {
  mockCurrent = false;
  await turnOn({ status: "granted", geo: { label: "Lyon" } });
  expect(mockSave).toHaveBeenCalledWith({ location_enabled: true, location: "Lyon" });
  jest.clearAllMocks();
  await turnOn({ status: "blocked" });
  await turnOn({ status: "no_fix" });
  expect(mockOfferSettings).not.toHaveBeenCalled();
  expect(mockReportError).not.toHaveBeenCalled();
});

it("turns Location on with a fix whose place name failed", async () => {
  await turnOn({ status: "granted", geo: { label: null, latitude: 45.76, longitude: 4.84 } });
  expect(mockSave).toHaveBeenCalledWith({ location_enabled: true });
  expect(mockReportError).not.toHaveBeenCalled();
});
