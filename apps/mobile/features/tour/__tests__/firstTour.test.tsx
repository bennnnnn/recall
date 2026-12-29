import { AppState, Keyboard, type AppStateStatus } from "react-native";
import { act, render, renderHook, screen } from "@testing-library/react-native";

import { FirstTour } from "@/features/tour/components/FirstTour";
import { useScript } from "@/features/tour/hooks/useScript";
import { useStreamedText } from "@/features/tour/hooks/useStreamedText";
import { isNewAccount, resetTouredForTest } from "@/features/tour/model/firstTour";
import { recordedReplies } from "@/features/tour/model/recordedReplies";
import type { User } from "@/lib/api";
import { emitAppEvent } from "@/lib/appEvents";

let mockUser: Partial<User> | null = null;
let mockValidated = true;
let mockNoChats = true;
let mockCovered = false;
let mockPath = "/";
jest.mock("expo-file-system/legacy", () => ({ documentDirectory: null }));
jest.mock("expo-router", () => ({ usePathname: () => mockPath }));
jest.mock("@/contexts/AuthContext", () => ({ useAuthOptional: () => ({ user: mockUser, profileValidated: mockValidated }) }));
jest.mock("@/features/chat/model/firstRun", () => ({ useNoChatsYet: () => mockNoChats }));
jest.mock("@/ui/overlay/fullScreenOpen", () => ({ useFullScreenOpen: () => mockCovered, useCountFullScreenOpen: () => {}, useCountWelcomePage: () => {} }));
jest.mock("@/features/tour/components/TourPage", () => {
  const { Text } = jest.requireActual("react-native");
  return { TourPage: ({ onClose }: { onClose: () => void }) => <Text onPress={onClose}>tour playing</Text> };
});

const hoursAgo = (hours: number) => new Date(Date.now() - hours * 3_600_000).toISOString();
const newUser = (id: string): Partial<User> => ({ id, ai_data_consent_at: hoursAgo(0) });
/** Each step starts the next one's timer in an effect, so time passes in small pieces. */
async function pass(ms: number) {
  for (let gone = 0; gone < ms; gone += 20) await act(async () => void (await jest.advanceTimersByTimeAsync(20)));
}

beforeEach(async () => {
  jest.useFakeTimers();
  mockUser = newUser("a");
  mockValidated = true;
  mockNoChats = true;
  mockCovered = false;
  mockPath = "/";
  await resetTouredForTest();
});
afterEach(() => jest.useRealTimers());

describe("the first tour", () => {
  it("plays once for a new account, and again for the next one made on this phone", async () => {
    const view = await render(<FirstTour />);
    await pass(500);
    expect(screen.getByText("tour playing")).toBeTruthy();
    await view.unmount();
    const again = await render(<FirstTour />);
    await pass(500);
    expect(screen.queryByText("tour playing")).toBeNull();
    mockUser = newUser("b");
    await again.rerender(<FirstTour />);
    await pass(500);
    expect(screen.getByText("tour playing")).toBeTruthy();
  });

  it.each([
    ["a profile the server has not confirmed", () => void (mockValidated = false)],
    ["nobody signed in", () => void (mockUser = null)],
    ["an account from before", () => void (mockUser = { id: "a", ai_data_consent_at: hoursAgo(48) })],
    ["an account with a chat", () => void (mockNoChats = false)],
    ["another page over the home", () => void (mockCovered = true)],
    ["a screen that is not the home", () => void (mockPath = "/consent")],
  ])("does not play for %s", async (_, arrange) => {
    arrange();
    await render(<FirstTour />);
    await pass(500);
    expect(screen.queryByText("tour playing")).toBeNull();
  });

  it("does not open over someone already typing on the home", async () => {
    let show = () => {};
    const listen = jest.spyOn(Keyboard, "addListener").mockImplementation((_, heard) => {
      show = heard as typeof show;
      return { remove: () => {} } as ReturnType<typeof Keyboard.addListener>;
    });
    mockNoChats = false; // the list has not landed
    const view = await render(<FirstTour />);
    await act(async () => show());
    mockNoChats = true;
    await view.rerender(<FirstTour />);
    await pass(500);
    expect(screen.queryByText("tour playing")).toBeNull();
    listen.mockRestore();
  });

  it("goes with its account when that is signed out", async () => {
    const view = await render(<FirstTour />);
    await pass(500);
    expect(screen.getByText("tour playing")).toBeTruthy();
    mockUser = null;
    await view.rerender(<FirstTour />);
    await pass(500);
    expect(screen.queryByText("tour playing")).toBeNull();
  });

  it("does not open over the answer to something already sent, from the scanner too", async () => {
    mockCovered = true; // the scanner, whose Send this is
    const view = await render(<FirstTour />);
    await act(async () => emitAppEvent("replyAsked", {}));
    mockCovered = false;
    await view.rerender(<FirstTour />);
    await pass(500);
    expect(screen.queryByText("tour playing")).toBeNull();
  });

  it("waits behind the phone's own prompt for its answer", async () => {
    const was = AppState.currentState;
    let change: (state: AppStateStatus) => void = () => {};
    const listen = jest.spyOn(AppState, "addEventListener").mockImplementation((_, heard) => {
      change = heard as typeof change;
      return { remove: () => {} } as ReturnType<typeof AppState.addEventListener>;
    });
    AppState.currentState = "inactive";
    await render(<FirstTour />);
    await pass(2000);
    expect(screen.queryByText("tour playing")).toBeNull();
    AppState.currentState = "active";
    await act(async () => change("active"));
    await pass(60);
    expect(screen.getByText("tour playing")).toBeTruthy();
    AppState.currentState = was;
    listen.mockRestore();
  });

  it("takes an account with no recorded agreement for an old one", () => {
    expect(isNewAccount({ ai_data_consent_at: null } as User)).toBe(false);
    expect(isNewAccount(null)).toBe(false);
  });
});

describe("a scene", () => {
  it("runs its steps in order, holds while something covers it, and goes on", async () => {
    const ran: string[] = [];
    const steps = ["one", "two"].map((name) => ({ after: 100, run: () => void ran.push(name) }));
    const { rerender } = await renderHook(
      (props: { playing: boolean }) => useScript(steps, { ...props, instant: false }),
      { initialProps: { playing: true } },
    );
    await pass(100);
    expect(ran).toEqual(["one"]);
    await rerender({ playing: false });
    await pass(1000);
    expect(ran).toEqual(["one"]);
    await rerender({ playing: true });
    await pass(100);
    expect(ran).toEqual(["one", "two"]);
  });

  it("never shows half an emoji", async () => {
    const reply = "\u{1F9E0}".repeat(40);
    const { result } = await renderHook(() => useStreamedText(reply, { started: true, playing: true, instant: false, ms: 1000 }));
    for (let step = 0; step < 10; step += 1) {
      await pass(60);
      expect(result.current.shown.isWellFormed()).toBe(true);
    }
    expect(result.current.shown.length).toBeGreaterThan(0);
  });

  it.each(["en", "es", "fr", "pt", "ru", "tr", "hi", "am"])("never stops inside a formula in %s", async (language) => {
    const reply = recordedReplies(language).scan;
    const { result } = await renderHook(() => useStreamedText(reply, { started: true, playing: true, instant: false, ms: 3500 }));
    while (!result.current.done) {
      await pass(60);
      expect((result.current.shown.match(/\$/g) ?? []).length % 2).toBe(0);
    }
    expect(result.current.shown).toBe(reply);
  });

  it("streams a reply to its end, or shows it whole under Reduce Motion", async () => {
    const reply = "a".repeat(200);
    const options = { started: true, playing: true, ms: 600 };
    const { result } = await renderHook(() => useStreamedText(reply, { ...options, instant: false }));
    await pass(120);
    expect(result.current.shown.length).toBeGreaterThan(0);
    expect(result.current.done).toBe(false);
    await pass(1000);
    expect(result.current).toEqual({ shown: reply, done: true });
    const whole = await renderHook(() => useStreamedText(reply, { ...options, instant: true }));
    expect(whole.result.current).toEqual({ shown: reply, done: true });
  });

  it.each(["en", "es", "fr", "pt", "ru", "tr", "hi", "am"])("has its own reply in %s, with the right answer", (language) => {
    const { question, scan, answer } = recordedReplies(language);
    // What the reply ends on: its answer box, or its last line.
    const end = /```answer\n([^`]*)```/.exec(scan)?.[1] ?? scan.trim().split("\n").pop()!;
    expect(end.replace(/\s/g, "")).toMatch(/x=9(\D|$)/);
    expect(answer.length).toBeGreaterThan(300);
    if (language !== "en") expect(question).not.toBe(recordedReplies("en").question);
  });
});
