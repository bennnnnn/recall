import * as Location from "expo-location";

import { getDeviceLocationLabel, hasLocationPermission, requestDeviceGeo } from "@/lib/deviceLocation";

jest.mock("@/lib/expoRuntime", () => ({ canUseDeviceLocation: () => true }));
jest.mock("expo-location", () => ({
  Accuracy: { Lowest: 1, Low: 2, Balanced: 3, High: 4, Highest: 5, BestForNavigation: 6 },
  getForegroundPermissionsAsync: jest.fn(),
  requestForegroundPermissionsAsync: jest.fn(),
  getLastKnownPositionAsync: jest.fn(),
  getCurrentPositionAsync: jest.fn(),
  hasServicesEnabledAsync: jest.fn(),
  reverseGeocodeAsync: jest.fn(),
}));

const mocked = Location as unknown as Record<
  | "getForegroundPermissionsAsync"
  | "requestForegroundPermissionsAsync"
  | "getLastKnownPositionAsync"
  | "getCurrentPositionAsync"
  | "hasServicesEnabledAsync"
  | "reverseGeocodeAsync",
  jest.Mock
>;
const at = (latitude: number, longitude: number, speed: number | null = null) => ({
  coords: { latitude, longitude, speed },
});
const oakland = [{ city: "Oakland", region: "CA", country: "United States" }];
const never = () => new Promise<never>(() => undefined);

describe("requestDeviceGeo", () => {
  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
    mocked.getForegroundPermissionsAsync.mockResolvedValue({ status: "granted", canAskAgain: true });
    mocked.hasServicesEnabledAsync.mockResolvedValue(true);
    mocked.reverseGeocodeAsync.mockResolvedValue(oakland);
  });
  afterEach(() => {
    jest.useRealTimers();
  });

  it("answers a chat send from a recent fix without asking for a new one", async () => {
    mocked.getLastKnownPositionAsync.mockResolvedValue(at(37.8, -122.27));
    await expect(requestDeviceGeo({ quick: true })).resolves.toEqual({
      status: "granted",
      geo: { label: "Oakland, CA, United States", latitude: 37.8, longitude: -122.27 },
    });
    expect(mocked.getLastKnownPositionAsync).toHaveBeenCalledWith({ maxAge: 120_000, requiredAccuracy: 500 });
    expect(mocked.getCurrentPositionAsync).not.toHaveBeenCalled();
  });

  it.each([
    [1.4, false],
    [-1, false],
    [2.5, true],
    [25, true],
  ])("reuses a recent fix taken at %p m/s unless it was on the move: new fix %p", async (speed, fresh) => {
    mocked.getLastKnownPositionAsync.mockResolvedValue(at(37.8, -122.27, speed));
    mocked.getCurrentPositionAsync.mockResolvedValue(at(37.9, -122.3));
    const result = await requestDeviceGeo({ quick: true });
    expect(result).toMatchObject({ status: "granted", geo: { latitude: fresh ? 37.9 : 37.8 } });
    expect(mocked.getCurrentPositionAsync).toHaveBeenCalledTimes(fresh ? 1 : 0);
  });

  it("asks for a new fix when there is no recent one", async () => {
    mocked.getLastKnownPositionAsync.mockResolvedValue(null);
    mocked.getCurrentPositionAsync.mockResolvedValue(at(37.8, -122.27));
    const result = await requestDeviceGeo({ quick: true });
    expect(result).toMatchObject({ status: "granted", geo: { latitude: 37.8 } });
    expect(mocked.getCurrentPositionAsync).toHaveBeenCalledWith({ accuracy: 3, mayShowUserSettingsDialog: true });
  });

  it("goes without a fix when none comes within five seconds", async () => {
    mocked.getLastKnownPositionAsync.mockRejectedValue(new Error("no provider"));
    mocked.getCurrentPositionAsync.mockReturnValue(never());
    const reading = requestDeviceGeo({ quick: true });
    await jest.advanceTimersByTimeAsync(4_999);
    let settled = false;
    void reading.then(() => { settled = true; });
    await Promise.resolve();
    expect(settled).toBe(false);
    await jest.advanceTimersByTimeAsync(1);
    await expect(reading).resolves.toEqual({ status: "no_fix" });
  });

  it("sends the coordinates alone when the place name is slow, and hands the name over when it comes", async () => {
    mocked.getLastKnownPositionAsync.mockResolvedValue(at(37.8, -122.27));
    let named!: (places: typeof oakland) => void;
    mocked.reverseGeocodeAsync.mockReturnValue(new Promise((resolve) => { named = resolve; }));
    const reading = requestDeviceGeo({ quick: true });
    await jest.advanceTimersByTimeAsync(1_500);
    const result = await reading;
    expect(result).toEqual({
      status: "granted",
      geo: { label: null, latitude: 37.8, longitude: -122.27, lateLabel: expect.any(Promise) },
    });
    named(oakland);
    await expect(result.status === "granted" ? result.geo.lateLabel : null).resolves.toBe("Oakland, CA, United States");
  });

  it("waits for a new fix and its place name for Settings", async () => {
    mocked.getCurrentPositionAsync.mockResolvedValue(at(37.8, -122.27));
    const result = await requestDeviceGeo();
    expect(result.status === "granted" ? result.geo.label : null).toBe("Oakland, CA, United States");
    expect(mocked.getLastKnownPositionAsync).not.toHaveBeenCalled();
  });

  // Android opens Play services' "Location Accuracy" / "turn on location" dialog for a fix
  // unless told not to: only a read the user asked for may show it.
  it.each([
    ["a chat send", () => requestDeviceGeo({ quick: true }), true],
    ["Settings", () => requestDeviceGeo(), true],
    ["the sync on app open", () => getDeviceLocationLabel(), false],
  ])("asks %s's new fix at city accuracy, settings dialog %p", async (_name, read, dialog) => {
    mocked.getLastKnownPositionAsync.mockResolvedValue(null);
    mocked.getCurrentPositionAsync.mockResolvedValue(at(37.8, -122.27));
    await read();
    expect(mocked.getCurrentPositionAsync).toHaveBeenCalledTimes(1);
    const [options] = mocked.getCurrentPositionAsync.mock.calls[0];
    expect(options.mayShowUserSettingsDialog).toBe(dialog);
    expect(options.accuracy).toBeLessThanOrEqual(3);
  });

  it.each([
    ["the phone's error code says so", { code: "ERR_LOCATION_SETTINGS_UNSATISFIED" }, true],
    ["the services read off after the failure", new Error("no provider"), false],
  ])("goes without a fix, not an error, when location is off: %s", async (_name, failure, enabled) => {
    // Permission granted, the Location toggle off: "Allow location access" was wrong (review).
    mocked.getLastKnownPositionAsync.mockResolvedValue(null);
    mocked.getCurrentPositionAsync.mockRejectedValue(failure);
    mocked.hasServicesEnabledAsync.mockResolvedValue(enabled);
    await expect(requestDeviceGeo({ quick: true })).resolves.toEqual({ status: "no_fix" });
    await expect(requestDeviceGeo()).resolves.toEqual({ status: "no_fix" });
  });

  it("still reports a fix that failed with location on as an error", async () => {
    mocked.getCurrentPositionAsync.mockRejectedValue(new Error("native"));
    await expect(requestDeviceGeo()).resolves.toEqual({ status: "error" });
  });

  it.each([
    [{ status: "undetermined", canAskAgain: true }],
    [{ status: "denied", canAskAgain: true }],
  ])("never shows the permission sheet for a read that may not ask (%j)", async (permission) => {
    mocked.getForegroundPermissionsAsync.mockResolvedValue(permission);
    await expect(getDeviceLocationLabel()).resolves.toBeNull();
    expect(mocked.requestForegroundPermissionsAsync).not.toHaveBeenCalled();
    expect(mocked.getCurrentPositionAsync).not.toHaveBeenCalled();
  });

  // A "Don't Allow" on the sheet just shown is the user's answer (owner, 2026-12-19), even when
  // iOS will not show the sheet again: only a refusal from before this ask is `blocked`.
  it.each([
    [{ status: "denied", canAskAgain: true }],
    [{ status: "denied", canAskAgain: false }],
  ])("reports a no on the sheet just shown as denied (%j)", async (answer) => {
    mocked.getForegroundPermissionsAsync.mockResolvedValue({ status: "undetermined", canAskAgain: true });
    mocked.requestForegroundPermissionsAsync.mockResolvedValue(answer);
    await expect(requestDeviceGeo({ quick: true })).resolves.toEqual({ status: "denied" });
    expect(mocked.getLastKnownPositionAsync).not.toHaveBeenCalled();
  });

  it("still reports a refused permission without reading a position", async () => {
    mocked.getForegroundPermissionsAsync.mockResolvedValue({ status: "denied", canAskAgain: false });
    await expect(requestDeviceGeo({ quick: true })).resolves.toEqual({ status: "blocked" });
    expect(mocked.getLastKnownPositionAsync).not.toHaveBeenCalled();
  });
});

describe("hasLocationPermission", () => {
  it.each([
    [{ status: "granted", canAskAgain: true }, true],
    [{ status: "undetermined", canAskAgain: true }, false],
    [{ status: "denied", canAskAgain: false }, false],
  ])("reads %j without asking: %p", async (permission, allowed) => {
    jest.clearAllMocks();
    mocked.getForegroundPermissionsAsync.mockResolvedValue(permission);
    await expect(hasLocationPermission()).resolves.toBe(allowed);
    expect(mocked.requestForegroundPermissionsAsync).not.toHaveBeenCalled();
  });

  it("is false when the permission cannot be read", async () => {
    mocked.getForegroundPermissionsAsync.mockRejectedValue(new Error("no module"));
    await expect(hasLocationPermission()).resolves.toBe(false);
  });
});
