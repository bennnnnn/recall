import { act, fireEvent, render } from "@testing-library/react-native";

import ModelsSettingsScreen from "@/features/account/screens/ModelsSettingsScreen";

const mockUpdateUser = jest.fn();
const mockBuildModelPreferences = jest.fn(
  (_auto: boolean, modelIds: Set<string>) => [...modelIds],
);
let mockIsPro = true;
let mockAutoEnabled = true;
let mockEnabledModelIds = ["free-chat"];
let mockUpgradeVisible = false;
const mockRefreshIfStale = jest.fn();
let mockModels = [
  {
    id: "free-chat",
    label: "Flash",
    description: "",
    tier: "flash",
    plan_access: "free",
    available: true,
    input_price_per_m: 0,
    output_price_per_m: 0,
    quota_multiplier: 1,
    healthy: true,
    latency_p50_ms: 1214,
  },
];

jest.mock("expo-router", () => ({
  Redirect: () => null,
  useFocusEffect: (cb: () => void) => cb(),
}));
const mockAppStateListeners = new Set<(state: string, returned: boolean) => void>();
jest.mock("@/lib/foregroundRefresh", () => ({
  onAppStateChange: (listener: (state: string, returned: boolean) => void) => {
    mockAppStateListeners.add(listener);
    return () => mockAppStateListeners.delete(listener);
  },
}));
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({
    token: "tok",
    user: { name: "bini" },
    updateUser: mockUpdateUser,
  }),
}));
jest.mock("@/hooks/useModels", () => ({
  buildModelPreferences: (...args: [boolean, Set<string>]) => mockBuildModelPreferences(...args),
  useModels: () => ({
    models: mockModels,
    isPaid: mockIsPro,
    autoEnabled: mockAutoEnabled,
    modelEnabledSet: new Set(mockEnabledModelIds),
    refreshIfStale: mockRefreshIfStale,
  }),
}));
jest.mock("@/contexts/actionFeedbackCore", () => ({
  useActionFeedbackOptional: () => null,
}));
jest.mock("@/features/billing/components/UpgradeSheet", () => ({
  UpgradeSheet: ({ visible }: { visible: boolean }) => {
    mockUpgradeVisible = visible;
    return null;
  },
}));

describe("models settings", () => {
  beforeEach(() => {
    mockUpdateUser.mockReset().mockResolvedValue(undefined);
    mockBuildModelPreferences.mockClear();
    mockRefreshIfStale.mockClear();
    mockIsPro = true;
    mockAutoEnabled = true;
    mockEnabledModelIds = ["free-chat"];
    mockUpgradeVisible = false;
    mockModels = [
      {
        id: "free-chat",
        label: "Flash",
        description: "",
        tier: "flash",
        plan_access: "free",
        available: true,
        input_price_per_m: 0,
        output_price_per_m: 0,
        quota_multiplier: 1,
        healthy: true,
        latency_p50_ms: 1214,
      },
    ];
  });

  it("keeps model controls without Usage or Advanced diagnostics", async () => {
    const { getByText, queryByText } = await render(<ModelsSettingsScreen />);

    expect(getByText("settings.model_auto")).toBeTruthy();
    expect(getByText("Flash")).toBeTruthy();
    expect(queryByText("settings.usage_daily")).toBeNull();
    expect(queryByText("settings.usage_group")).toBeNull();
    expect(queryByText("settings.advanced")).toBeNull();
    expect(queryByText("settings.usage_split")).toBeNull();
    expect(queryByText("settings.prompt_window")).toBeNull();
    expect(queryByText("settings.model_latency")).toBeNull();
  });

  it("reads the live catalog when the screen gains focus", async () => {
    await render(<ModelsSettingsScreen />);
    expect(mockRefreshIfStale).toHaveBeenCalled();
  });

  it("reads the live catalog again on a return while it shows", async () => {
    mockAppStateListeners.clear();
    await render(<ModelsSettingsScreen />);
    mockRefreshIfStale.mockClear();
    for (const listener of mockAppStateListeners) listener("active", false);
    expect(mockRefreshIfStale).not.toHaveBeenCalled();
    for (const listener of mockAppStateListeners) listener("active", true);
    // The mocked focus effect runs on each render and is never cleaned up: one listener or more.
    expect(mockRefreshIfStale).toHaveBeenCalled();
  });

  // Review of the network audit: with no catalog of this account's yet (its read out, failed or
  // empty), Auto off saved the fallback's one model in place of the plan's models. The switches
  // hold, and say the catalog is loading.
  it("holds every switch while this account has no catalog", async () => {
    const { MODEL_CATALOG_FALLBACK } = jest.requireActual("@/lib/models/catalogFallback");
    mockModels = MODEL_CATALOG_FALLBACK;
    const { getAllByRole, getByText } = await render(<ModelsSettingsScreen />);
    expect(getByText("common.loading")).toBeTruthy();
    for (const row of getAllByRole("switch")) expect(row.props.accessibilityState.disabled).toBe(true);
    await fireEvent.press(getByText("settings.model_auto"));
    expect(mockUpdateUser).not.toHaveBeenCalled();
  });

  it("still saves model preferences when Auto is toggled", async () => {
    const { getByText } = await render(<ModelsSettingsScreen />);
    await fireEvent.press(getByText("settings.model_auto"));
    expect(mockUpdateUser).toHaveBeenCalledWith({ enabled_models: ["free-chat"] });
  });

  // The one model left on looked pale like a broken control, with no reason given.
  it("keeps the last enabled model protected when Auto is off, and says why", async () => {
    mockAutoEnabled = false;
    const { getByRole, getByText } = await render(<ModelsSettingsScreen />);

    expect(getByRole("switch", { name: "Flash" }).props.accessibilityState).toEqual({
      checked: true,
      disabled: true,
    });
    expect(getByText("settings.model_last_on")).toBeTruthy();
  });

  it("says why Auto cannot be switched off while no model is on", async () => {
    mockEnabledModelIds = [];
    const { getByRole, getByText, queryByText } = await render(<ModelsSettingsScreen />);

    expect(getByRole("switch", { name: "settings.model_auto" }).props.accessibilityState.disabled).toBe(true);
    expect(getByText("settings.model_auto_needs_model")).toBeTruthy();
    expect(queryByText("settings.model_auto_summary")).toBeNull();
  });

  it("gives an unlocked switch no lock reason", async () => {
    const { queryByText } = await render(<ModelsSettingsScreen />);
    expect(queryByText("settings.model_last_on")).toBeNull();
    expect(queryByText("settings.model_auto_needs_model")).toBeNull();
  });

  it("preserves degraded metadata and disables an unavailable model", async () => {
    mockModels = [
      {
        ...mockModels[0],
        id: "offline-chat",
        label: "Offline",
        available: false,
        healthy: false,
      },
    ];
    mockEnabledModelIds = [];
    const { getByRole, getByText } = await render(<ModelsSettingsScreen />);

    expect(getByText("settings.model_degraded")).toBeTruthy();
    expect(getByRole("switch", { name: "Offline" }).props.accessibilityState).toEqual({
      checked: false,
      disabled: true,
    });
  });

  it("does not count a stale unavailable model as the last usable model", async () => {
    mockAutoEnabled = false;
    mockEnabledModelIds = ["free-chat", "down"];
    mockModels.push({ ...mockModels[0], id: "down", label: "Down", available: false });
    const view = await render(<ModelsSettingsScreen />);
    for (const name of ["Flash", "Down"]) {
      expect(view.getByRole("switch", { name }).props.accessibilityState.disabled).toBe(true);
    }
    await fireEvent.press(view.getByText("settings.model_auto"));
    expect(mockUpdateUser).toHaveBeenCalledWith({ enabled_models: ["free-chat"] });
  });

  it("keeps Pro-locked model rows actionable for the upgrade sheet", async () => {
    mockIsPro = false;
    mockModels = [
      {
        ...mockModels[0],
        id: "smart-chat",
        label: "Smart",
        plan_access: "pro",
      },
    ];
    mockEnabledModelIds = [];
    const { getByRole, getByText } = await render(<ModelsSettingsScreen />);
    const smartSwitch = getByRole("switch", { name: "Smart" });

    expect(getByText("plans.pro")).toBeTruthy();
    expect(smartSwitch.props.accessibilityState.disabled).toBe(false);
    await fireEvent.press(smartSwitch);
    expect(mockUpgradeVisible).toBe(true);
    expect(mockUpdateUser).not.toHaveBeenCalled();
  });

  it("rolls controlled model draft state back after a failed save", async () => {
    mockAutoEnabled = false;
    mockModels = [
      mockModels[0],
      { ...mockModels[0], id: "balanced-chat", label: "Balanced" },
    ];
    let reject!: (error: Error) => void;
    mockUpdateUser.mockReturnValueOnce(
      new Promise((_resolve, rejectPromise) => {
        reject = rejectPromise;
      }),
    );
    const { getByRole } = await render(<ModelsSettingsScreen />);

    await fireEvent.press(getByRole("switch", { name: "Balanced" }));
    // On at once, and still a switch while it saves: no spinner in its place.
    expect(getByRole("switch", { name: "Balanced" }).props.accessibilityState.checked).toBe(true);
    expect(() => getByRole("progressbar")).toThrow();

    await act(async () => {
      reject(new Error("offline"));
    });
    expect(getByRole("switch", { name: "Balanced" }).props.accessibilityState.checked).toBe(false);
  });

  it("saves a tap made while another saves, in order, never dropping it", async () => {
    // The owner's report (2026-11-11): switches tapped quickly did not all move.
    mockAutoEnabled = true;
    mockEnabledModelIds = ["free-chat"];
    mockModels = [
      mockModels[0],
      { ...mockModels[0], id: "balanced-chat", label: "Balanced" },
    ];
    mockUpdateUser.mockReturnValue(new Promise(() => {}));
    const { getByRole } = await render(<ModelsSettingsScreen />);

    await fireEvent.press(getByRole("switch", { name: "Balanced" }));
    await fireEvent.press(getByRole("switch", { name: "settings.model_auto" }));
    expect(mockUpdateUser).toHaveBeenCalledTimes(2);
    expect(getByRole("switch", { name: "Balanced" }).props.accessibilityState.checked).toBe(true);
    expect(getByRole("switch", { name: "settings.model_auto" }).props.accessibilityState.checked).toBe(false);
  });

  it("names the default and puts a newly enabled model first with Auto off", async () => {
    mockAutoEnabled = false;
    mockEnabledModelIds = ["free-chat"];
    mockModels = [
      ...mockModels,
      { ...mockModels[0], id: "smart-chat", label: "Smart", plan_access: "free" },
    ];
    const view = await render(<ModelsSettingsScreen />);
    expect(view.getByText("settings.model_default")).toBeTruthy();
    await fireEvent.press(view.getByRole("switch", { name: "Smart" }));
    expect(mockUpdateUser).toHaveBeenCalledWith({ enabled_models: ["smart-chat", "free-chat"] });
  });
});
