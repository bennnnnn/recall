import { act, fireEvent, render, renderHook } from "@testing-library/react-native";
import { AccessibilityInfo, AppState, type AppStateStatus } from "react-native";

import { AFTER_PLANS_CLOSE_MS, PRO_WELCOME_MS, ProWelcome } from "@/features/billing/components/ProWelcome";
import { useFullScreenOpen } from "@/ui/overlay/fullScreenOpen";
import en from "@/lib/i18n/en.json";

// The thanks for going Pro as it shows: after the plans page has gone, only for its account,
// one line with confetti, closing by itself or on a tap.

const mockEnglish = en as Record<string, string>;
jest.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, string>) =>
      (mockEnglish[key] ?? key).replace(/\{\{(\w+)\}\}/g, (_match, name: string) => options?.[name] ?? ""),
  }),
}));
let mockReduceMotion: boolean | null = false;
jest.mock("@/lib/theme/reduceMotion", () => ({ useReduceMotionSetting: () => mockReduceMotion }));
jest.mock("@/features/billing/components/Confetti", () => {
  const { View } = jest.requireActual("react-native");
  return { CONFETTI_MS: 2600, Confetti: () => <View testID="confetti" /> };
});
let mockAccount: string | null = "user-1";
jest.mock("@/contexts/AuthContext", () => ({
  useAuthOptional: () => ({ user: mockAccount ? { id: mockAccount } : null }),
}));
type Due = { account: string } | null;
const mockDue = { value: null as Due, listeners: new Set<() => void>() };
function mockSetDue(value: Due) {
  mockDue.value = value;
  mockDue.listeners.forEach((listener) => listener());
}
jest.mock("@/features/billing/model/proWelcome", () => ({
  proWelcomeDue: () => mockDue.value,
  subscribeProWelcome: (listener: () => void) => {
    mockDue.listeners.add(listener);
    return () => mockDue.listeners.delete(listener);
  },
  dismissProWelcome: () => mockSetDue(null),
}));

async function showWelcome() {
  const screen = await render(<ProWelcome />);
  await act(async () => mockSetDue({ account: "user-1" }));
  // The plans page is still sliding away: nothing yet.
  expect(screen.queryByTestId("pro-welcome")).toBeNull();
  await act(async () => {
    jest.advanceTimersByTime(AFTER_PLANS_CLOSE_MS);
  });
  return screen;
}

let appStateListener: ((state: AppStateStatus) => void) | null = null;

beforeEach(() => {
  jest.spyOn(AccessibilityInfo, "isScreenReaderEnabled").mockResolvedValue(false);
  jest.spyOn(AppState, "addEventListener").mockImplementation((_type, listener) => {
    appStateListener = listener as (state: AppStateStatus) => void;
    return { remove: jest.fn() } as never;
  });
  jest.useFakeTimers();
  mockAccount = "user-1";
  mockReduceMotion = false;
  mockDue.value = null;
  mockDue.listeners.clear();
});

afterEach(() => {
  jest.useRealTimers();
});

it("thanks the user in one line, with confetti", async () => {
  const screen = await showWelcome();
  expect(screen.getByText("Thanks for going Pro!")).toBeOnTheScreen();
  expect(screen.getByTestId("confetti")).toBeOnTheScreen();
});

it("keeps the thread visible behind the translucent welcome", async () => {
  const { result } = await renderHook(useFullScreenOpen);
  const screen = await showWelcome();
  expect(screen.getByTestId("pro-welcome")).toBeOnTheScreen();
  expect(result.current).toBe(false);
});

it("closes for good by itself once the confetti has fallen", async () => {
  const screen = await showWelcome();
  await act(async () => {
    jest.advanceTimersByTime(PRO_WELCOME_MS);
  });
  expect(mockDue.value).toBeNull();
  expect(screen.queryByTestId("pro-welcome")).toBeNull();
});

it("closes for good on a tap", async () => {
  const screen = await showWelcome();
  await act(async () => {
    fireEvent.press(screen.getByTestId("pro-welcome"));
  });
  expect(mockDue.value).toBeNull();
  expect(screen.queryByTestId("pro-welcome")).toBeNull();
});

it.each([true, null])("drops no confetti while Reduce Motion is %s", async (setting) => {
  mockReduceMotion = setting;
  const screen = await showWelcome();
  expect(screen.getByText("Thanks for going Pro!")).toBeOnTheScreen();
  expect(screen.queryByTestId("confetti")).toBeNull();
});

it("shows nothing to another account (a sign-out before it opened)", async () => {
  const screen = await render(<ProWelcome />);
  mockAccount = "user-2";
  await act(async () => mockSetDue({ account: "user-1" }));
  await act(async () => {
    jest.advanceTimersByTime(AFTER_PLANS_CLOSE_MS);
  });
  expect(screen.queryByTestId("pro-welcome")).toBeNull();
});

it("waits behind an OS alert (the trial reminder's permission), then gets its full time", async () => {
  const screen = await showWelcome();
  await act(async () => appStateListener?.("inactive"));
  await act(async () => {
    jest.advanceTimersByTime(PRO_WELCOME_MS * 3);
  });
  expect(screen.getByTestId("pro-welcome")).toBeOnTheScreen();
  await act(async () => appStateListener?.("active"));
  await act(async () => {
    jest.advanceTimersByTime(PRO_WELCOME_MS);
  });
  expect(screen.queryByTestId("pro-welcome")).toBeNull();
});

it("waits for a tap with a screen reader on, never closing mid-sentence", async () => {
  jest.spyOn(AccessibilityInfo, "isScreenReaderEnabled").mockResolvedValue(true);
  const screen = await showWelcome();
  await act(async () => {
    jest.advanceTimersByTime(PRO_WELCOME_MS * 3);
  });
  expect(screen.getByTestId("pro-welcome")).toBeOnTheScreen();
});

it("goes when its account signs out while it shows", async () => {
  const screen = await showWelcome();
  mockAccount = null;
  await screen.rerender(<ProWelcome />);
  expect(screen.queryByTestId("pro-welcome")).toBeNull();
});
