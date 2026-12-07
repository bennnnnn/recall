import { act, fireEvent, render } from "@testing-library/react-native";
import { Dimensions, StyleSheet } from "react-native";

import { AFTER_PLANS_CLOSE_MS, ProWelcomeSheet } from "@/features/billing/components/ProWelcomeSheet";
import en from "@/lib/i18n/en.json";

// The welcome to Pro as it shows: after the plans page has gone, only for its account, in the
// page's own benefit words, with a trial's renewal only on the store's date.

const mockEnglish = en as Record<string, string>;
jest.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, string>) =>
      (mockEnglish[key] ?? key).replace(/\{\{(\w+)\}\}/g, (_match, name: string) => options?.[name] ?? ""),
  }),
}));
jest.mock("react-native-safe-area-context", () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 34, left: 0, right: 0 }),
}));
jest.mock("@/lib/theme/reduceMotion", () => ({ useReduceMotion: () => false }));
let mockAccount: string | null = "user-1";
jest.mock("@/contexts/AuthContext", () => ({
  useAuthOptional: () => ({ user: mockAccount ? { id: mockAccount } : null }),
}));
jest.mock("@/lib/datetime/format", () => ({ formatDate: () => "Dec 10, 2026" }));
type Due = { account: string; trial: boolean; renews: Date | null } | null;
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

async function showWelcome(due: NonNullable<Due>) {
  const screen = await render(<ProWelcomeSheet />);
  expect(screen.queryByTestId("pro-welcome")).toBeNull();
  await act(async () => mockSetDue(due));
  // The plans page is still sliding away: nothing yet.
  expect(screen.queryByTestId("pro-welcome")).toBeNull();
  await act(async () => {
    jest.advanceTimersByTime(AFTER_PLANS_CLOSE_MS);
  });
  return screen;
}

beforeEach(() => {
  jest.useFakeTimers();
  mockAccount = "user-1";
  mockDue.value = null;
  mockDue.listeners.clear();
});

afterEach(() => {
  jest.useRealTimers();
});

it("welcomes a purchase with what Pro unlocks, in the plans page's words and no counts", async () => {
  const screen = await showWelcome({ account: "user-1", trial: false, renews: null });
  expect(screen.getByText("Welcome to Pro")).toBeOnTheScreen();
  expect(screen.getByText("Thanks for joining. Here's what's yours now.")).toBeOnTheScreen();
  for (const line of ["Unlimited chat (fair use)", "Live talk", "More AI images", "More web searches"]) {
    expect(screen.getByText(line)).toBeOnTheScreen();
  }
  const unlocked = screen.getByTestId("pro-welcome-unlocked");
  expect(unlocked.queryAll((node) => node.type === "Text").some((node) => /\d/.test(String(node.props.children)))).toBe(false);
});

it("says a trial is on and the day the store renews it", async () => {
  const screen = await showWelcome({ account: "user-1", trial: true, renews: new Date(2026, 11, 10) });
  expect(screen.getByText("Your free trial is on. Pro renews on Dec 10, 2026.")).toBeOnTheScreen();
});

it("names no day the store did not give", async () => {
  const screen = await showWelcome({ account: "user-1", trial: true, renews: null });
  expect(screen.getByText("Your free trial is on.")).toBeOnTheScreen();
});

it("closes for good from its one button", async () => {
  const screen = await showWelcome({ account: "user-1", trial: false, renews: null });
  await act(async () => {
    fireEvent.press(screen.getByText("Get started"));
  });
  expect(mockDue.value).toBeNull();
  expect(screen.queryByTestId("pro-welcome")).toBeNull();
});

it("shows nothing to another account (a sign-out before it opened)", async () => {
  const screen = await render(<ProWelcomeSheet />);
  mockAccount = "user-2";
  await act(async () => mockSetDue({ account: "user-1", trial: false, renews: null }));
  await act(async () => {
    jest.advanceTimersByTime(AFTER_PLANS_CLOSE_MS);
  });
  expect(screen.queryByTestId("pro-welcome")).toBeNull();
});

it.each([
  ["a small phone (iPhone SE)", { width: 375, height: 667 }],
  ["a large phone (iPhone Pro Max)", { width: 440, height: 956 }],
])("cuts no line short on %s, the text at its largest", async (_label, size) => {
  jest.spyOn(Dimensions, "get").mockReturnValue({ ...size, scale: 3, fontScale: 1.3 });
  const screen = await showWelcome({ account: "user-1", trial: true, renews: new Date(2026, 11, 10) });
  const texts = screen.getByTestId("pro-welcome").queryAll((node) => node.type === "Text");
  expect(texts.length).toBeGreaterThan(5);
  for (const text of texts) {
    expect(text.props.numberOfLines).toBeUndefined();
    // Lines wrap in their row rather than push it wider than the sheet.
    const style = StyleSheet.flatten(text.props.style) ?? {};
    expect(style.width).toBeUndefined();
  }
  expect(screen.getByTestId("pro-welcome-start")).toBeOnTheScreen();
});
