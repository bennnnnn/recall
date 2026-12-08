import { act, fireEvent, render } from "@testing-library/react-native";
import { StyleSheet } from "react-native";

import { HomeContent } from "@/features/home/components/HomeContent";
import { HomeFoot } from "@/features/chat/components/HomeFoot";
import { startersDone } from "@/features/chat/model/firstRunStarters";
import { emitAppEvent } from "@/lib/appEvents";

import en from "@/lib/i18n/en.json";

// The first-run starters: only for someone who has never chatted, once the server's list says
// so; a tap opens the scanner or fills the composer; gone for good once dismissed or chatted.

const mockEnglish = en as Record<string, string>;
jest.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => mockEnglish[key] ?? key }),
  initReactI18next: { type: "3rdParty", init: () => undefined },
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
// The last-chat card has its own tests.
jest.mock("@/features/chat/components/LastChatCard", () => ({ LastChatCard: () => null }));
jest.mock("expo-router", () => ({ useRouter: () => ({ push: jest.fn() }) }));
jest.mock("react-native-safe-area-context", () => ({ useSafeAreaInsets: () => ({ top: 0, bottom: 34, left: 0, right: 0 }) }));
const mockKeyboard = { height: 0 };
jest.mock("@/ui/hooks/useKeyboardHeight", () => ({ useKeyboardHeight: () => mockKeyboard.height }));
const mockSetInput = jest.fn();
jest.mock("@/features/chat/context/ComposerDraftContext", () => ({
  useComposerDraftApiOptional: () => ({ setInput: mockSetInput }),
}));
// The saved choice, as its file holds it.
const mockFiles = new Map<string, string>();
jest.mock("expo-file-system/legacy", () => ({
  documentDirectory: "file:///doc/",
  getInfoAsync: async (path: string) => ({ exists: mockFiles.has(path) }),
  readAsStringAsync: async (path: string) => mockFiles.get(path) ?? "",
  writeAsStringAsync: async (path: string, value: string) => {
    mockFiles.set(path, value);
  },
  deleteAsync: async (path: string) => {
    mockFiles.delete(path);
  },
}));
// The drawer's list, as the server sent it this session (or not yet). Built inside the mock:
// firstRunStarters subscribes to it as it loads, before this file's own consts exist.
type List = { chats: number; fetched: boolean } | null;
jest.mock("@/features/chat/model/chatListCache", () => {
  const store = { value: null as List, listeners: new Set<() => void>() };
  const groups = new Map<number, object>();
  const empty = { pinned: [], today: [], yesterday: [], last_7_days: [], this_month: [], older: [], archived: [] };
  const groupsOf = (list: NonNullable<List>) => {
    if (!groups.has(list.chats)) {
      const today = Array.from({ length: list.chats }, (_, i) => ({ id: `c${i}`, title: "Fractions" }));
      groups.set(list.chats, { ...empty, today });
    }
    return groups.get(list.chats);
  };
  return {
    getCachedChatList: () => (store.value ? groupsOf(store.value) : undefined),
    getChatListFetchedAt: () => (store.value?.fetched ? 1 : undefined),
    subscribeChatList: (listener: () => void) => {
      store.listeners.add(listener);
      return () => store.listeners.delete(listener);
    },
    mockStore: store,
  };
});
const mockList = (jest.requireMock("@/features/chat/model/chatListCache") as {
  mockStore: { value: List; listeners: Set<() => void> };
}).mockStore;
function mockSetList(value: List) {
  mockList.value = value;
  mockList.listeners.forEach((listener) => listener());
}

/** A fresh launch: the session's value forgotten, the file as it was. */
function launch() {
  startersDone.reset();
  const draw = async (onScan: (() => void) | null = jest.fn(), padOpen = false) => {
    const view = await render(
      <HomeContent
        composerActive={false}
        footer={<HomeFoot onOpenScanner={onScan ?? undefined} padOpen={padOpen} />}
      />,
    );
    await act(async () => {});
    return view;
  };
  return { draw, act, fireEvent, events: { emitAppEvent } };
}

beforeEach(() => {
  mockKeyboard.height = 0;
  mockFiles.clear();
  mockSetInput.mockClear();
  mockList.value = { chats: 0, fetched: true };
});

it("offers a new account three ways to begin, under the greeting", async () => {
  const { draw } = launch();
  const view = await draw();
  expect(view.getByText("Try one of these")).toBeOnTheScreen();
  expect(view.getByText("Snap a photo of your homework")).toBeOnTheScreen();
  expect(view.getByText("Teach me fractions, step by step")).toBeOnTheScreen();
  expect(view.getByText("Help me write an email to my teacher")).toBeOnTheScreen();
  // Under the greeting: the starters come after it in the home.
  const drawn = JSON.stringify(view.toJSON());
  expect(drawn.indexOf("Hi, Bini")).toBeLessThan(drawn.indexOf("Try one of these"));
});

it("opens the scanner, or puts the question in the composer", async () => {
  const onScan = jest.fn();
  const { draw, fireEvent } = launch();
  const view = await draw(onScan);
  await fireEvent.press(view.getByTestId("home-starter-scan"));
  expect(onScan).toHaveBeenCalledTimes(1);
  await fireEvent.press(view.getByTestId("home-starter-learn"));
  expect(mockSetInput).toHaveBeenCalledWith("Teach me fractions, step by step");
  await fireEvent.press(view.getByTestId("home-starter-write"));
  expect(mockSetInput).toHaveBeenLastCalledWith("Help me write an email to my teacher");
});

it("leaves the scan row out where nothing can open the scanner", async () => {
  const { draw } = launch();
  const view = await draw(null);
  expect(view.queryByTestId("home-starter-scan")).toBeNull();
  expect(view.getByTestId("home-starter-learn")).toBeOnTheScreen();
});

it.each([
  ["an account that has chatted (an app update, a reinstall)", { chats: 2, fetched: true }],
  ["before the server's list is read", { chats: 0, fetched: false }],
  ["with no list yet", null],
])("shows nothing to %s", async (_label, list) => {
  mockList.value = list;
  const { draw } = launch();
  const view = await draw();
  expect(view.queryByTestId("home-starters")).toBeNull();
  expect(view.getByText("Hi, Bini")).toBeOnTheScreen();
});

it("is gone for good once hidden, after a relaunch too", async () => {
  const one = launch();
  const first = await one.draw();
  await one.act(async () => {
    one.fireEvent.press(first.getByTestId("home-starters-hide"));
  });
  expect(first.queryByTestId("home-starters")).toBeNull();
  await first.unmount();
  const again = await launch().draw();
  expect(again.queryByTestId("home-starters")).toBeNull();
});

it("is gone for good once a chat exists, even if every chat is deleted later", async () => {
  const { draw, act } = launch();
  const view = await draw();
  expect(view.getByTestId("home-starters")).toBeOnTheScreen();
  await act(async () => mockSetList({ chats: 1, fetched: true }));
  expect(view.queryByTestId("home-starters")).toBeNull();
  await act(async () => mockSetList({ chats: 0, fetched: true }));
  expect(view.queryByTestId("home-starters")).toBeNull();
});

it("is gone for good after a new chat's first reply, though the home never saw that chat", async () => {
  const { draw, act, events } = launch();
  events.emitAppEvent("chatTitleArrived", { chatId: "c1", title: "Fractions" });
  await act(async () => {});
  const view = await draw();
  expect(view.queryByTestId("home-starters")).toBeNull();
});

it.each([
  ["the keyboard is up for the user's own words", { keyboard: 300, pad: false }],
  ["the maths pad is open, leaving them no room", { keyboard: 0, pad: true }],
])("steps aside while %s", async (_label, { keyboard, pad }) => {
  mockKeyboard.height = keyboard;
  const view = await launch().draw(jest.fn(), pad);
  expect(view.queryByTestId("home-starters")).toBeNull();
  expect(view.getByText("Hi, Bini")).toBeOnTheScreen();
});

it("is gone for good once the list holds a chat, with no home on screen", async () => {
  launch();
  await act(async () => mockSetList({ chats: 1, fetched: true }));
  await act(async () => mockSetList({ chats: 0, fetched: true }));
  const view = await launch().draw();
  expect(view.queryByTestId("home-starters")).toBeNull();
});

it("wraps rather than cuts a line, each row a full touch target", async () => {
  const view = await launch().draw();
  for (const text of view.getByTestId("home-starters").queryAll((node) => node.type === "Text")) {
    expect(text.props.numberOfLines).toBeUndefined();
  }
  for (const key of ["scan", "learn", "write"]) {
    const row = view.getByTestId(`home-starter-${key}`);
    expect(StyleSheet.flatten(row.props.style).minHeight).toBeGreaterThanOrEqual(44);
  }
});
