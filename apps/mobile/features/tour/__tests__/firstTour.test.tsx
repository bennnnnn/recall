import { act, render, renderHook, screen } from "@testing-library/react-native";

import { FirstTour } from "@/features/tour/components/FirstTour";
import { useScript } from "@/features/tour/hooks/useScript";
import { useStreamedText } from "@/features/tour/hooks/useStreamedText";
import { isNewAccount, resetTouredForTest } from "@/features/tour/model/firstTour";
import { recordedReplies } from "@/features/tour/model/recordedReplies";
import type { User } from "@/lib/api";

let mockUser: Partial<User> | null = null;
let mockChats: unknown[] = [];
let mockCovered = false;
let mockPath = "/";
jest.mock("expo-file-system/legacy", () => ({ documentDirectory: null }));
jest.mock("expo-router", () => ({ usePathname: () => mockPath }));
jest.mock("@/contexts/AuthContext", () => ({ useAuthOptional: () => ({ user: mockUser }) }));
jest.mock("@/features/chat/model/chatListCache", () => ({
  subscribeChatList: () => () => {},
  getCachedChatList: () => mockChats,
  getChatListFetchedAt: () => 1,
}));
jest.mock("@/features/chat/model/listSections", () => ({ allChatsFromGroups: (list: unknown[]) => list }));
jest.mock("@/ui/overlay/fullScreenOpen", () => ({ useFullScreenOpen: () => mockCovered, useCountFullScreenOpen: () => {} }));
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
  mockChats = [];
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
    ["nobody signed in", () => void (mockUser = null)],
    ["an account from before", () => void (mockUser = { id: "a", ai_data_consent_at: hoursAgo(48) })],
    ["an account with a chat", () => void (mockChats = [{}])],
    ["another page over the home", () => void (mockCovered = true)],
    ["a screen that is not the home", () => void (mockPath = "/consent")],
  ])("does not play for %s", async (_, arrange) => {
    arrange();
    await render(<FirstTour />);
    await pass(500);
    expect(screen.queryByText("tour playing")).toBeNull();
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
    expect(scan.replace(/\s/g, "")).toContain("x=9");
    expect(answer.length).toBeGreaterThan(300);
    if (language !== "en") expect(question).not.toBe(recordedReplies("en").question);
  });
});
