import { act, fireEvent, render } from "@testing-library/react-native";
import { Dimensions, StyleSheet } from "react-native";

import { HomeContent } from "@/features/home/components/HomeContent";
import en from "@/lib/i18n/en.json";

// The first-run starters: only for someone who has never chatted, once the server's list says
// so; a tap opens the scanner or fills the composer; gone for good once dismissed or chatted.

const mockEnglish = en as Record<string, string>;
jest.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => mockEnglish[key] ?? key }),
}));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ user: { id: "user-1" }, token: "token-1" }) }));
jest.mock("@/features/todos/hooks/useTodosActions", () => ({ useTodosActions: () => ({ handleMarkDone: jest.fn() }) }));
jest.mock("@/features/todos/context/TodosContext", () => ({
  useTodos: () => ({ todos: [], loading: false, remindersReady: true, homeNudgeDismissed: new Set<string>() }),
}));
jest.mock("@/features/home/model/homeWelcome", () => ({
  homeGreeting: () => ({ hello: "Hi, Bini", question: "What are you working on?" }),
}));
jest.mock("@/lib/haptics", () => ({ tap: jest.fn() }));
jest.mock("expo-router", () => ({ useRouter: () => ({ push: jest.fn() }) }));
jest.mock("react-native-safe-area-context", () => ({ useSafeAreaInsets: () => ({ top: 0, bottom: 34, left: 0, right: 0 }) }));
const mockSetInput = jest.fn();
jest.mock("@/features/chat/context/ComposerDraftContext", () => ({
  useComposerDraftApiOptional: () => ({ setInput: mockSetInput }),
}));
// The saved choice, as its file holds it.
const mockFiles = new Map<string, string>();
jest.mock("@/lib/storage/filePrefs", () => ({
  ...jest.requireActual("@/lib/storage/filePrefs"),
  prefFilePath: (name: string) => name,
  readPrefFile: async (path: string) => mockFiles.get(path) ?? null,
  writePrefFile: async (path: string, value: string) => {
    mockFiles.set(path, value);
  },
}));
// The drawer's list, as the server sent it this session (or not yet).
type List = { chats: number; fetched: boolean } | null;
const mockList = { value: null as List, listeners: new Set<() => void>() };
const emptyGroups = { pinned: [], today: [], yesterday: [], last_7_days: [], this_month: [], older: [], archived: [] };
const mockGroups = new Map<number, object>();
function groupsOf(list: NonNullable<List>) {
  if (!mockGroups.has(list.chats)) {
    const today = Array.from({ length: list.chats }, (_, i) => ({ id: `c${i}`, title: "Fractions" }));
    mockGroups.set(list.chats, { ...emptyGroups, today });
  }
  return mockGroups.get(list.chats);
}
function setList(value: List) {
  mockList.value = value;
  mockList.listeners.forEach((listener) => listener());
}
jest.mock("@/features/chat/model/chatListCache", () => ({
  getCachedChatList: () => (mockList.value ? groupsOf(mockList.value) : undefined),
  getChatListFetchedAt: () => (mockList.value?.fetched ? 1 : undefined),
  subscribeChatList: (listener: () => void) => {
    mockList.listeners.add(listener);
    return () => mockList.listeners.delete(listener);
  },
}));

type Home = typeof import("@/features/home/components/HomeContent");
type Events = typeof import("@/lib/appEvents");

/** The home as a fresh launch loads it: the saved choice read from its file again. */
function launch(): { Home: Home["HomeContent"]; events: Events } {
  let Home: Home["HomeContent"] | undefined;
  let events: Events | undefined;
  jest.isolateModules(() => {
    Home = (jest.requireActual("@/features/home/components/HomeContent") as Home).HomeContent;
    events = jest.requireActual("@/lib/appEvents");
  });
  return { Home: Home!, events: events! };
}

async function draw(Home: typeof HomeContent = HomeContent, onScan: (() => void) | undefined = jest.fn()) {
  const view = await render(<Home composerActive={false} onScan={onScan} />);
  await act(async () => {});
  return view;
}

beforeEach(() => {
  mockFiles.clear();
  mockSetInput.mockClear();
  mockList.listeners.clear();
  mockList.value = { chats: 0, fetched: true };
});

it("offers a new account three ways to begin under the greeting", async () => {
  const view = await draw(launch().Home);
  expect(view.getByText("Try one of these")).toBeOnTheScreen();
  expect(view.getByText("Snap a photo of your homework")).toBeOnTheScreen();
  expect(view.getByText("Teach me fractions, step by step")).toBeOnTheScreen();
  expect(view.getByText("Help me write an email to my teacher")).toBeOnTheScreen();
  // Under the greeting, which stays the home's first child.
  const greeting = view.getByRole("header");
  expect(greeting.parent?.children[0]).toBe(greeting);
});

it("opens the scanner, or puts the question in the composer", async () => {
  const onScan = jest.fn();
  const view = await draw(launch().Home, onScan);
  fireEvent.press(view.getByTestId("home-starter-scan"));
  expect(onScan).toHaveBeenCalledTimes(1);
  fireEvent.press(view.getByTestId("home-starter-learn"));
  expect(mockSetInput).toHaveBeenCalledWith("Teach me fractions, step by step");
  fireEvent.press(view.getByTestId("home-starter-write"));
  expect(mockSetInput).toHaveBeenLastCalledWith("Help me write an email to my teacher");
});

it("leaves the scan row out where nothing can open the scanner", async () => {
  const view = await draw(launch().Home, undefined);
  expect(view.queryByTestId("home-starter-scan")).toBeNull();
  expect(view.getByTestId("home-starter-learn")).toBeOnTheScreen();
});

it.each([
  ["an account that has chatted (an app update, a reinstall)", { chats: 2, fetched: true }],
  ["before the server's list is read", { chats: 0, fetched: false }],
  ["with no list yet", null],
])("shows nothing to %s", async (_label, list) => {
  mockList.value = list;
  const view = await draw(launch().Home);
  expect(view.queryByTestId("home-starters")).toBeNull();
  expect(view.getByText("Hi, Bini")).toBeOnTheScreen();
});

it("is gone for good once hidden, after a relaunch too", async () => {
  const first = await draw(launch().Home);
  await act(async () => {
    fireEvent.press(first.getByTestId("home-starters-hide"));
  });
  expect(first.queryByTestId("home-starters")).toBeNull();
  await first.unmount();
  const again = await draw(launch().Home);
  expect(again.queryByTestId("home-starters")).toBeNull();
});

it("is gone for good once a chat exists, even if every chat is deleted later", async () => {
  const { Home } = launch();
  const view = await draw(Home);
  expect(view.getByTestId("home-starters")).toBeOnTheScreen();
  await act(async () => setList({ chats: 1, fetched: true }));
  expect(view.queryByTestId("home-starters")).toBeNull();
  await act(async () => setList({ chats: 0, fetched: true }));
  expect(view.queryByTestId("home-starters")).toBeNull();
});

it("is gone for good after a new chat's first reply, though the home never saw that chat", async () => {
  const { Home, events } = launch();
  events.emitAppEvent("chatTitleArrived", { chatId: "c1", title: "Fractions" });
  await act(async () => {});
  const view = await draw(Home);
  expect(view.queryByTestId("home-starters")).toBeNull();
});

it.each([
  ["a small phone (iPhone SE)", { width: 375, height: 667 }],
  ["a large phone (iPhone Pro Max)", { width: 440, height: 956 }],
])("wraps rather than cuts a line on %s, with text at its largest", async (_label, size) => {
  jest.spyOn(Dimensions, "get").mockReturnValue({ ...size, scale: 3, fontScale: 1.3 });
  const view = await draw(launch().Home);
  for (const text of view.getByTestId("home-starters").queryAll((node) => node.type === "Text")) {
    expect(text.props.numberOfLines).toBeUndefined();
  }
  // Each row is a full touch target.
  for (const key of ["scan", "learn", "write"]) {
    const row = view.getByTestId(`home-starter-${key}`);
    expect(StyleSheet.flatten(row.props.style).minHeight).toBeGreaterThanOrEqual(44);
  }
});
