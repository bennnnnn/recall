import React from "react";
import { Text } from "react-native";
import { act, render } from "@testing-library/react-native";

import { ActionFeedbackContext, type ActionFeedbackApi } from "@/contexts/actionFeedbackCore";
import { useBootstrapSync } from "@/contexts/useBootstrapSync";
import { api, type User } from "@/lib/api";
import { getDeviceLocationLabel, locationAccessDenied } from "@/lib/deviceLocation";
import { registerPlanChangeListener } from "@/features/billing/model/purchases";
import { attachPushForegroundSync } from "@/features/notifications/model/pushNotifications";
import { onAppEvent } from "@/lib/appEvents";
import { ApiRequestError } from "@/lib/api/errorBody";

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));
jest.mock("@/lib/api", () => ({ api: { updateMe: jest.fn(), syncSubscription: jest.fn() } }));
let mockDeviceZone = "America/Los_Angeles";
jest.mock("@/lib/datetime/deviceTimezone", () => ({ getDeviceTimezone: () => mockDeviceZone }));
// The OS's clock-change event (expo-localization) and the app's returns to the foreground.
const mockClockListeners = new Set<() => void>();
jest.mock("@/lib/datetime/phoneClock", () => ({
  onPhoneClockChange: (listener: () => void) => {
    mockClockListeners.add(listener);
    return () => { mockClockListeners.delete(listener); };
  },
}));
const mockAppStateListeners = new Set<(state: string, returned: boolean) => void>();
jest.mock("@/lib/foregroundRefresh", () => ({
  onAppStateChange: (listener: (state: string, returned: boolean) => void) => {
    mockAppStateListeners.add(listener);
    return () => { mockAppStateListeners.delete(listener); };
  },
}));
jest.mock("@/lib/deviceLocation", () => ({ getDeviceLocationLabel: jest.fn(), locationAccessDenied: jest.fn() }));
jest.mock("@/features/notifications/model/pushNotifications", () => ({ attachPushForegroundSync: jest.fn() }));
const mockSyncRecords = new Map<string, { account: string; at: number }>();
jest.mock("@/lib/storage/syncRecords", () => ({
  recentSyncAt: jest.fn(async (kind: string, account: string, maxAgeMs: number) => {
    const record = mockSyncRecords.get(kind);
    if (!record || record.account !== account) return null;
    return Date.now() - record.at < maxAgeMs ? record.at : null;
  }),
  recordSync: jest.fn(async (kind: string, account: string) => {
    mockSyncRecords.set(kind, { account, at: Date.now() });
  }),
}));
const mockFollowStoreTrial = jest.fn();
jest.mock("@/features/billing/model/trialReminder", () => ({
  followStoreTrial: (trial: unknown) => mockFollowStoreTrial(trial),
}));
const mockStoreReady = { value: true, listeners: new Set<() => void>() };
jest.mock("@/features/billing/model/purchases", () => ({
  configurePurchases: jest.fn(async () => undefined), isPurchasesConfigured: () => true,
  isStoreReady: () => mockStoreReady.value,
  subscribeStoreReady: (listener: () => void) => {
    mockStoreReady.listeners.add(listener);
    return () => mockStoreReady.listeners.delete(listener);
  },
  registerPlanChangeListener: jest.fn(),
}));

const userA = { id: "a", timezone: "UTC", location_enabled: false } as User;
const userB = { id: "b", timezone: "America/Los_Angeles", location_enabled: false } as User;
const setUser = jest.fn();

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((yes) => { resolve = yes; });
  return { promise, resolve };
}

function Probe({ user, token }: { user: User | null; token: string | null }) {
  useBootstrapSync({ user, token, setUser });
  return <Text>{user?.id ?? "out"}</Text>;
}

beforeEach(() => {
  jest.clearAllMocks();
  mockSyncRecords.clear();
  mockDeviceZone = "America/Los_Angeles";
  (api.updateMe as jest.Mock).mockResolvedValue(userA);
  (getDeviceLocationLabel as jest.Mock).mockResolvedValue(null);
  (locationAccessDenied as jest.Mock).mockResolvedValue(false);
  (registerPlanChangeListener as jest.Mock).mockResolvedValue(jest.fn());
});

it("does not restore a user when timezone sync returns after signout", async () => {
  const update = deferred<User>();
  (api.updateMe as jest.Mock).mockReturnValue(update.promise);
  const rendered = await render(<Probe user={userA} token="a" />);
  await rendered.rerender(<Probe user={null} token={null} />);
  await act(async () => { update.resolve({ ...userA, timezone: "America/Los_Angeles" }); });
  expect(setUser).not.toHaveBeenCalled();
});

it("does not send a stale location lookup after switching accounts", async () => {
  const location = deferred<string | null>();
  (getDeviceLocationLabel as jest.Mock).mockReturnValue(location.promise);
  const rendered = await render(<Probe user={{ ...userA, timezone: userB.timezone, location_enabled: true }} token="a" />);
  await rendered.rerender(<Probe user={userB} token="b" />);
  await act(async () => { location.resolve("San Francisco"); });
  expect(api.updateMe).not.toHaveBeenCalled();
});

it("ignores the old account's subscription response and detached listener", async () => {
  const subscription = deferred<User>();
  (api.syncSubscription as jest.Mock).mockReturnValue(subscription.promise);
  const rendered = await render(<Probe user={{ ...userA, timezone: userB.timezone }} token="a" />);
  const previousListener = (registerPlanChangeListener as jest.Mock).mock.calls[0][0];
  await act(async () => { previousListener(true); });
  await rendered.rerender(<Probe user={userB} token="b" />);
  await act(async () => { subscription.resolve({ ...userA, plan: "pro" }); previousListener(false); });
  expect(setUser).not.toHaveBeenCalled();
  expect(api.syncSubscription).toHaveBeenCalledTimes(1);
});

it("a store plan change brings the plan's features with it", async () => {
  (api.syncSubscription as jest.Mock).mockResolvedValue({ ...userA, plan: "pro", features: ["image_generation"] });
  await render(<Probe user={{ ...userA, timezone: userB.timezone }} token="a" />);
  const listener = (registerPlanChangeListener as jest.Mock).mock.calls[0][0];
  await act(async () => { listener(true); });
  const applyUpdate = setUser.mock.calls[0][0];
  expect(applyUpdate({ ...userA, name: "Kept", features: [] })).toEqual({
    ...userA, name: "Kept", plan: "pro", features: ["image_generation"],
  });
});

it("compares the store's plan with the plan the server holds now", async () => {
  const rendered = await render(<Probe user={{ ...userA, timezone: userB.timezone, plan: "free" }} token="a" />);
  await act(async () => {});
  const serverPlan = (registerPlanChangeListener as jest.Mock).mock.calls[0][2] as () => string;
  expect(serverPlan()).toBe("free");
  await rendered.rerender(<Probe user={{ ...userA, timezone: userB.timezone, plan: "pro" }} token="a" />);
  expect(serverPlan()).toBe("pro");
});

it("hands the store's trial to the trial reminder on each store update", async () => {
  await render(<Probe user={{ ...userA, timezone: userB.timezone }} token="a" />);
  await act(async () => {});
  const onTrial = (registerPlanChangeListener as jest.Mock).mock.calls[0][1] as (trial: unknown) => void;
  const trial = { ends: new Date(Date.UTC(2026, 11, 3)), productId: "recall_pro", planId: null };
  await act(async () => { onTrial(trial); });
  expect(mockFollowStoreTrial).toHaveBeenCalledWith(trial);
});

it("announces the synced time zone, which moves every reminder's quiet hours", async () => {
  const announced = jest.fn();
  const stop = onAppEvent("userUpdated", announced);
  (api.updateMe as jest.Mock).mockResolvedValue({ ...userA, timezone: userB.timezone });
  await render(<Probe user={userA} token="a" />);
  expect(announced).toHaveBeenCalledWith({ fields: ["timezone"] });
  announced.mockClear();
  await render(<Probe user={userB} token="b" />);
  expect(announced).not.toHaveBeenCalled();
  stop();
});

it("merges only the synced timezone into the current account", async () => {
  (api.updateMe as jest.Mock).mockResolvedValue({ ...userA, name: "Old name", timezone: userB.timezone });
  await render(<Probe user={userA} token="a" />);
  const applyUpdate = setUser.mock.calls[0][0];
  expect(applyUpdate({ ...userA, name: "New name" })).toEqual({ ...userA, name: "New name", timezone: userB.timezone });
  expect(applyUpdate(userB)).toEqual(userB);
  expect(applyUpdate(null)).toBeNull();
});

it("keeps one RevenueCat setup across an access-token refresh", async () => {
  const { configurePurchases } = jest.requireMock("@/features/billing/model/purchases") as { configurePurchases: jest.Mock };
  const rendered = await render(<Probe user={{ ...userA, timezone: userB.timezone }} token="a" />);
  await act(async () => {});
  await rendered.rerender(<Probe user={{ ...userA, timezone: userB.timezone }} token="a-refreshed" />);
  await act(async () => {});
  expect(configurePurchases).toHaveBeenCalledTimes(1);
  expect(registerPlanChangeListener).toHaveBeenCalledTimes(1);
});

it("follows the store's plan once a set-up that failed is run again and gets through", async () => {
  const { configurePurchases } = jest.requireMock("@/features/billing/model/purchases") as { configurePurchases: jest.Mock };
  mockStoreReady.value = false;
  configurePurchases.mockRejectedValueOnce(new Error("offline"));
  await render(<Probe user={{ ...userA, timezone: userB.timezone }} token="a" />);
  await act(async () => {});
  expect(registerPlanChangeListener).not.toHaveBeenCalled();
  await act(async () => {
    mockStoreReady.value = true;
    mockStoreReady.listeners.forEach((listener) => listener());
  });
  expect(registerPlanChangeListener).toHaveBeenCalledTimes(1);
});

it("hands the push sync the app's toasts, so a push token failure is not silent", async () => {
  const feedback: ActionFeedbackApi = {
    show: jest.fn(), success: jest.fn(), info: jest.fn(), warning: jest.fn(), error: jest.fn(), dismiss: jest.fn(),
  };
  await render(
    <ActionFeedbackContext.Provider value={feedback}>
      <Probe user={{ ...userA, push_notifications_enabled: true }} token="a" />
    </ActionFeedbackContext.Provider>,
  );
  await act(async () => {});
  expect(attachPushForegroundSync).toHaveBeenCalledWith("a", true, "a", feedback);
});

describe("location label", () => {
  const located = { ...userA, timezone: userB.timezone, location_enabled: true, location: "Paris" } as User;

  it("reads the device location at most once an hour while the server has a label", async () => {
    (getDeviceLocationLabel as jest.Mock).mockResolvedValue("Lyon");
    (api.updateMe as jest.Mock).mockResolvedValue({ ...located, location: "Lyon" });
    const rendered = await render(<Probe user={located} token="a" />);
    await act(async () => {});
    expect(getDeviceLocationLabel).toHaveBeenCalledTimes(1);
    expect(api.updateMe).toHaveBeenCalledWith("a", { location: "Lyon" });

    // The server's new label, the hourly token refresh and the next launch read nothing.
    await rendered.rerender(<Probe user={{ ...located, location: "Lyon" }} token="a-refreshed" />);
    await act(async () => {});
    await rendered.unmount();
    await render(<Probe user={{ ...located, location: "Lyon" }} token="a2" />);
    await act(async () => {});
    expect(getDeviceLocationLabel).toHaveBeenCalledTimes(1);
  });

  it("records the read before the new label shows, so that re-run finds it", async () => {
    (getDeviceLocationLabel as jest.Mock).mockResolvedValue("Lyon");
    (api.updateMe as jest.Mock).mockResolvedValue({ ...located, location: "Lyon" });
    let recordedFirst: boolean | null = null;
    setUser.mockImplementationOnce(() => { recordedFirst = mockSyncRecords.has("location"); });
    await render(<Probe user={located} token="a" />);
    await act(async () => {});
    expect(recordedFirst).toBe(true);
  });

  it("reads it now when the server has no label, even after a read today", async () => {
    mockSyncRecords.set("location", { account: "a", at: Date.now() });
    (getDeviceLocationLabel as jest.Mock).mockResolvedValue("Lyon");
    (api.updateMe as jest.Mock).mockResolvedValue({ ...located, location: "Lyon" });
    await render(<Probe user={{ ...located, location: null }} token="a" />);
    await act(async () => {});
    expect(getDeviceLocationLabel).toHaveBeenCalledTimes(1);
  });

  const returnToApp = () =>
    act(async () => { for (const listener of [...mockAppStateListeners]) listener("active", true); });

  it("reads again on a return to the app once the saved place is an hour old", async () => {
    // A place saved in San Francisco that morning answered the weather in New York that
    // evening: only the next launch read the phone again (review, 2026-11-09).
    (getDeviceLocationLabel as jest.Mock).mockResolvedValue("Paris");
    await render(<Probe user={located} token="a" />);
    await act(async () => {});
    await returnToApp();
    expect(getDeviceLocationLabel).toHaveBeenCalledTimes(1);
    mockSyncRecords.set("location", { account: "a", at: Date.now() - 61 * 60_000 });
    (getDeviceLocationLabel as jest.Mock).mockResolvedValue("New York, NY");
    await returnToApp();
    expect(getDeviceLocationLabel).toHaveBeenCalledTimes(2);
    expect(api.updateMe).toHaveBeenLastCalledWith("a", { location: "New York, NY" });
    // Opening the app never shows the permission sheet (Android's settings dialog: deviceLocation).
    for (const args of (getDeviceLocationLabel as jest.Mock).mock.calls) expect(args).toEqual([]);
  });

  it("saves the place even when it has not changed: the server dates the place it reads", async () => {
    (getDeviceLocationLabel as jest.Mock).mockResolvedValue("Paris");
    await render(<Probe user={located} token="a" />);
    await act(async () => {});
    expect(api.updateMe).toHaveBeenCalledWith("a", { location: "Paris" });
  });

  it("clears the saved place when the phone no longer lets Recall read it, and leaves the switch", async () => {
    // Turned off in iOS Settings, the last city answered the weather indefinitely.
    (locationAccessDenied as jest.Mock).mockResolvedValue(true);
    await render(<Probe user={located} token="a" />);
    await act(async () => {});
    expect(getDeviceLocationLabel).not.toHaveBeenCalled();
    expect(api.updateMe).toHaveBeenCalledWith("a", { location: null });
    expect(api.updateMe).not.toHaveBeenCalledWith("a", expect.objectContaining({ location_enabled: false }));
  });

  it("tries again next launch when the label could not be saved", async () => {
    (getDeviceLocationLabel as jest.Mock).mockResolvedValue("Lyon");
    (api.updateMe as jest.Mock).mockRejectedValue(new Error("offline"));
    const warn = jest.spyOn(console, "warn").mockImplementation(() => {});
    await render(<Probe user={located} token="a" />);
    await act(async () => {});
    expect(mockSyncRecords.has("location")).toBe(false);
    warn.mockRestore();
  });
});

describe("zone report", () => {
  const atHome = { ...userA, timezone: "America/Los_Angeles" } as User;
  const zonePatches = () => (api.updateMe as jest.Mock).mock.calls.filter(([, body]) => "timezone" in body);
  const clockChanged = () => act(async () => { for (const listener of [...mockClockListeners]) listener(); });
  const returnToForeground = (returned = true) =>
    act(async () => { for (const listener of [...mockAppStateListeners]) listener("active", returned); });
  const answer = (zone: string) => ({ ...atHome, timezone: zone });

  it("sends a new zone the moment the OS reports it, once", async () => {
    const announced = jest.fn();
    const stop = onAppEvent("userUpdated", announced);
    (api.updateMe as jest.Mock).mockResolvedValue(answer("Asia/Kathmandu"));
    await render(<Probe user={atHome} token="a" />);
    await clockChanged();
    expect(zonePatches()).toEqual([]);

    mockDeviceZone = "Asia/Kathmandu";
    await clockChanged();
    await clockChanged();
    expect(zonePatches()).toEqual([["a", { timezone: "Asia/Kathmandu" }]]);
    expect(announced.mock.calls).toEqual([[{ fields: ["timezone"] }]]);
    stop();
  });

  it("a return to the foreground sends nothing when the zone is the server's, one after a flight", async () => {
    (api.updateMe as jest.Mock).mockResolvedValue(answer("Pacific/Kiritimati"));
    await render(<Probe user={atHome} token="a" />);
    await returnToForeground();
    expect(zonePatches()).toEqual([]);

    mockDeviceZone = "Pacific/Kiritimati";
    // iOS's inactive and back (Control Centre) is not a return.
    await returnToForeground(false);
    expect(zonePatches()).toEqual([]);
    await returnToForeground();
    await returnToForeground();
    expect(zonePatches()).toEqual([["a", { timezone: "Pacific/Kiritimati" }]]);
  });

  it("sends one report for the events that come while it is in flight", async () => {
    const update = deferred<User>();
    (api.updateMe as jest.Mock).mockReturnValue(update.promise);
    await render(<Probe user={atHome} token="a" />);
    mockDeviceZone = "Asia/Kathmandu";
    await clockChanged();
    await returnToForeground();
    await clockChanged();
    expect(zonePatches()).toHaveLength(1);
    await act(async () => { update.resolve(answer("Asia/Kathmandu")); });
    expect(zonePatches()).toHaveLength(1);
  });

  it("sends the newer zone once the report in flight lands", async () => {
    const first = deferred<User>();
    (api.updateMe as jest.Mock).mockReturnValueOnce(first.promise).mockResolvedValue(answer("Pacific/Kiritimati"));
    await render(<Probe user={atHome} token="a" />);
    mockDeviceZone = "Asia/Kathmandu";
    await clockChanged();
    mockDeviceZone = "Pacific/Kiritimati";
    await clockChanged();
    await act(async () => { first.resolve(answer("Asia/Kathmandu")); });
    expect(zonePatches().map(([, body]) => body.timezone)).toEqual(["Asia/Kathmandu", "Pacific/Kiritimati"]);
  });

  it("does not send a zone the server refused again; a failed send is tried on the next return", async () => {
    const warn = jest.spyOn(console, "warn").mockImplementation(() => {});
    (api.updateMe as jest.Mock).mockRejectedValue(new ApiRequestError(422, '{"detail":"Invalid IANA timezone name."}'));
    await render(<Probe user={atHome} token="a" />);
    mockDeviceZone = "Mars/Olympus_Mons";
    await returnToForeground();
    await returnToForeground();
    expect(zonePatches()).toHaveLength(1);

    (api.updateMe as jest.Mock).mockRejectedValueOnce(new TypeError("Network request failed"));
    mockDeviceZone = "Asia/Kathmandu";
    await returnToForeground();
    (api.updateMe as jest.Mock).mockResolvedValue(answer("Asia/Kathmandu"));
    await returnToForeground();
    expect(zonePatches().map(([, body]) => body.timezone)).toEqual(["Mars/Olympus_Mons", "Asia/Kathmandu", "Asia/Kathmandu"]);
    warn.mockRestore();
  });

  it("stops listening at sign-out", async () => {
    const rendered = await render(<Probe user={atHome} token="a" />);
    await rendered.rerender(<Probe user={null} token={null} />);
    mockDeviceZone = "Asia/Kathmandu";
    await clockChanged();
    await returnToForeground();
    expect(zonePatches()).toEqual([]);
    expect(mockClockListeners.size + mockAppStateListeners.size).toBe(0);
  });
});
