import { act, render } from "@testing-library/react-native";
import MemorySettingsScreen from "@/features/memory/screens/MemorySettingsScreen";
import { reportReconnected } from "@/lib/network/reconnectRefresh";

let mockSession = 1;
let mockToken: string | null = "token-a";
let mockFocused = true;
let mockMemory = true;
let mockSensitive: { disabled?: boolean; subtitle?: string };
const mockFetch = jest.fn();
const mockUpdate = jest.fn();
const mockFeedback = { error: jest.fn() };
const mockRouter = { push: jest.fn() };
const mockT = (key: string, args?: { count?: number }) => args?.count != null ? `${args.count} saved` : key;
let mockSwitch: { onValueChange: (next: boolean) => void; busy?: boolean };
let mockLink: { onPress: () => void; value?: string };
let mockRetry: () => void;
let mockStateTitle: string | undefined;
let mockCached: unknown[] | undefined;
const mockCacheListeners = new Set<() => void>();
const loaded = (rows: unknown[]) => ({ data: rows, error: null });
const failed = { data: null, error: new Error("Request failed: 500") };
jest.mock("@/lib/api", () => ({
  api: { clearMemories: jest.fn() },
}));
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => mockSession }));
jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ token: mockToken, user: { id: "user-a", memory_enabled: mockMemory }, updateUser: mockUpdate }) }));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => mockFeedback }));
jest.mock("react-i18next", () => ({ useTranslation: () => ({ t: mockT }) }));
jest.mock("@/lib/theme/colors", () => ({ useTheme: () => ({}) }));
jest.mock("@/ui/feedback/StateView", () => ({
  StateView: ({ onRetry, title }: { onRetry: () => void; title?: string }) => { mockRetry = onRetry; mockStateTitle = title; return null; },
}));
jest.mock("@/features/account/components/settingsUi", () => ({
  // The real save: it calls the account's updateUser and reports a failure.
  useSettingSave: jest.requireActual("@/features/account/components/settingsUi").useSettingSave,
  SettingsPage: ({ children }: { children: React.ReactNode }) => children,
  SettingsGroup: ({ children }: { children: React.ReactNode }) => children,
  SettingsSwitchRow: (props: typeof mockSwitch & { title: string }) => {
    if (props.title === "settings.memory") mockSwitch = props;
    else mockSensitive = props;
    return null;
  },
  SettingsLinkRow: (props: typeof mockLink & { title: string }) => {
    if (props.title === "settings.memory_view") mockLink = props;
    return null;
  },
}));
jest.mock("@/features/memory/model/memoryListCache", () => ({
  fetchMemories: (...args: unknown[]) => mockFetch(...args),
  getCachedMemories: () => mockCached,
  subscribeMemoriesCache: (listener: () => void) => { mockCacheListeners.add(listener); return () => mockCacheListeners.delete(listener); },
}));
jest.mock("expo-router", () => ({
  Redirect: () => null, useRouter: () => mockRouter,
  useFocusEffect: (effect: () => void | (() => void)) => {
    const React = jest.requireActual("react");
    const focused = mockFocused;
    React.useEffect(() => focused ? effect() : undefined, [effect, focused]);
  },
}));
beforeEach(() => {
  jest.clearAllMocks(); mockSession = 1; mockToken = "token-a"; mockFocused = true;
  mockMemory = true;
  mockCached = undefined;
  mockFetch.mockResolvedValue(loaded([])); mockUpdate.mockResolvedValue(undefined);
});

it("does not put an old account's count in the next account", async () => {
  let resolve!: (result: ReturnType<typeof loaded>) => void;
  mockFetch.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  const ui = await render(<MemorySettingsScreen />);
  mockSession++; mockToken = "token-b"; await ui.rerender(<MemorySettingsScreen />);
  await act(async () => { resolve(loaded([{}, {}, {}])); });
  expect(mockLink.value).toBe("0 saved");
});

it.each(["account", "blur-refocus", "unmount"])("rejects old toggle/navigation callbacks after %s", async (change) => {
  const ui = await render(<MemorySettingsScreen />);
  const toggle = mockSwitch.onValueChange;
  const navigate = mockLink.onPress;
  if (change === "account") mockSession++;
  if (change === "blur-refocus") {
    mockFocused = false; await ui.rerender(<MemorySettingsScreen />);
    mockFocused = true; await ui.rerender(<MemorySettingsScreen />);
  }
  if (change === "unmount") await ui.unmount();
  await act(() => { toggle(false); navigate(); });
  expect(mockUpdate).not.toHaveBeenCalled();
  expect(mockRouter.push).not.toHaveBeenCalled();
});

it("hides a previous account's failed toggle", async () => {
  let reject!: (error: Error) => void;
  mockUpdate.mockReturnValueOnce(new Promise((_, fail) => { reject = fail; }));
  const ui = await render(<MemorySettingsScreen />);
  await act(() => { mockSwitch.onValueChange(false); });
  mockSession++; mockToken = "token-b"; await ui.rerender(<MemorySettingsScreen />);
  await act(async () => { reject(new Error("offline")); });
  expect(mockFeedback.error).not.toHaveBeenCalled();
});

it("says so when a toggle does not save", async () => {
  mockUpdate.mockRejectedValueOnce(new Error("offline"));
  await render(<MemorySettingsScreen />);
  await act(async () => { mockSwitch.onValueChange(false); });
  expect(mockFeedback.error).toHaveBeenCalledWith("settings.setting_save_failed");
});

it("saves every tap, in order, never holding one back while another saves", async () => {
  // The owner's report (2026-11-11): a switch tapped while saving did not move.
  let resolve!: () => void;
  mockUpdate.mockReturnValueOnce(new Promise<void>((done) => { resolve = done; }));
  await render(<MemorySettingsScreen />);
  await act(() => { mockSwitch.onValueChange(false); mockSwitch.onValueChange(true); });
  expect(mockUpdate.mock.calls).toEqual([[{ memory_enabled: false }], [{ memory_enabled: mockMemory }]]);
  // Never a spinner in the switch's place.
  expect(mockSwitch.busy).toBeUndefined();
  await act(async () => { resolve(); });
});

it("refreshes the saved count when returning from the memory screen", async () => {
  mockFetch.mockResolvedValueOnce(loaded([{}, {}])).mockResolvedValueOnce(loaded([{}]));
  const ui = await render(<MemorySettingsScreen />);
  expect(mockLink.value).toBe("2 saved");
  mockFocused = false; await ui.rerender(<MemorySettingsScreen />);
  mockFocused = true; await ui.rerender(<MemorySettingsScreen />);
  expect(mockLink.value).toBe("1 saved");
});

it("offers retry when the memory count cannot load", async () => {
  mockFetch.mockResolvedValueOnce(failed).mockResolvedValueOnce(loaded([{}]));
  await render(<MemorySettingsScreen />);
  expect(mockRetry).toEqual(expect.any(Function));
  // Only the count behind "View memories" failed: the switches above it loaded.
  expect(mockStateTitle).toBe("memory.load_failed");
  await act(() => { mockRetry(); });
  expect(mockFetch).toHaveBeenLastCalledWith("token-a", { force: true });
  expect(mockLink.value).toBe("1 saved");
});

it("updates the displayed count when a pending deletion rolls back after navigation", async () => {
  mockFetch.mockResolvedValueOnce(loaded([]));
  await render(<MemorySettingsScreen />);
  expect(mockLink.value).toBe("0 saved");
  await act(() => { mockCached = [{}]; mockCacheListeners.forEach((notify) => notify()); });
  expect(mockLink.value).toBe("1 saved");
});

it("reads the count again once the API answers after an outage, only while the page has focus", async () => {
  jest.useFakeTimers();
  try {
    const ui = await render(<MemorySettingsScreen />);
    expect(mockFetch).toHaveBeenCalledTimes(1);
    const apiBack = () => act(async () => {
      reportReconnected();
      await jest.advanceTimersByTimeAsync(10_000);
    });
    await apiBack();
    expect(mockFetch).toHaveBeenCalledTimes(2);
    expect(mockFetch).toHaveBeenLastCalledWith("token-a", { force: false });
    mockFocused = false;
    await ui.rerender(<MemorySettingsScreen />);
    await apiBack();
    expect(mockFetch).toHaveBeenCalledTimes(2);
  } finally {
    jest.useRealTimers();
  }
});

// Review: an edit on a Memory page dropped the list, the count read none and hid, and the
// page on screen never read it again.
it("reads the count again when an edit drops the list, keeping it shown meanwhile", async () => {
  let resolve!: (result: ReturnType<typeof loaded>) => void;
  mockFetch.mockResolvedValueOnce(loaded([{}, {}])).mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  await render(<MemorySettingsScreen />);
  expect(mockLink.value).toBe("2 saved");
  await act(async () => { mockCached = undefined; mockCacheListeners.forEach((notify) => notify()); });
  expect(mockFetch).toHaveBeenCalledTimes(2);
  // The read is on its way: the count stays shown, never hidden as none.
  expect(mockLink.value).toBe("2 saved");
  await act(async () => { resolve(loaded([{}])); });
  expect(mockLink.value).toBe("1 saved");
});

it("explains why the sensitive memory control is disabled while Memory is off", async () => {
  mockMemory = false;
  await render(<MemorySettingsScreen />);
  expect(mockSensitive).toMatchObject({ disabled: true, subtitle: "settings.memory_paused" });
});
