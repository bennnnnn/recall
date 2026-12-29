import { act, render, screen } from "@testing-library/react-native";

import { ComposerPlaceholder } from "@/features/chat/components/ComposerControls";
import { EXAMPLE_KEYS } from "@/features/chat/hooks/useTypedExamples";
import { firstRunOver } from "@/features/chat/model/firstRun";
import { homeOnScreen } from "@/features/home/model/homeOnScreen";
import { emitAppEvent } from "@/lib/appEvents";

import en from "@/lib/i18n/en.json";

// The home's empty box types examples of what to ask, for an account that has never chatted.

const mockEnglish = en as Record<string, string>;
const mockT = (key: string) => mockEnglish[key] ?? key;
jest.mock("react-i18next", () => ({
  useTranslation: () => ({ t: mockT }),
  initReactI18next: { type: "3rdParty", init: () => undefined },
}));
const mockPhone = { keyboard: 0, still: false, lowPower: false, attached: false };
jest.mock("@/ui/hooks/useKeyboardHeight", () => ({ useKeyboardHeight: () => mockPhone.keyboard }));
jest.mock("@/lib/power/lowPower", () => ({ useLowPower: () => mockPhone.lowPower }));
jest.mock("@/lib/theme/reduceMotion", () => ({
  useReduceMotion: () => mockPhone.still,
  useReduceMotionSetting: () => mockPhone.still,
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
// firstRun subscribes to it as it loads, before this file's own consts exist.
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

const ASK = "Ask Raylem";
const words = () => screen.getByTestId("chat-composer-placeholder", { includeHiddenElements: true }).props.children as string;
const pass = (ms: number) => act(async () => jest.advanceTimersByTime(ms));

/** The home's box after a fresh launch: the session's value forgotten, the file as it was. */
async function launch() {
  firstRunOver.reset();
  const view = await render(<ComposerPlaceholder bottom={0} hasAttachment={mockPhone.attached} />);
  await act(async () => {});
  return view;
}

/** Every text the box shows over `ms`. */
async function shown(ms: number): Promise<Set<string>> {
  const seen = new Set<string>();
  for (let at = 0; at < ms; at += 20) {
    await pass(20);
    seen.add(words());
  }
  return seen;
}

beforeEach(() => {
  jest.useFakeTimers();
  Object.assign(mockPhone, { keyboard: 0, still: false, lowPower: false, attached: false });
  mockFiles.clear();
  mockList.value = { chats: 0, fetched: true };
  homeOnScreen.set(true);
});
afterEach(() => {
  homeOnScreen.set(false);
  jest.useRealTimers();
});

it("types each example letter by letter, erases it and goes on to the next", async () => {
  await launch();
  expect(words()).toBe(ASK);
  const seen = await shown(30_000);
  for (const key of EXAMPLE_KEYS) expect(seen).toContain(mockEnglish[key]);
  expect(seen).toContain("Teach");
});

it.each([
  ["has chatted", () => (mockList.value = { chats: 2, fetched: true })],
  ["has a list not read yet", () => (mockList.value = { chats: 0, fetched: false })],
  ["has no list yet", () => (mockList.value = null)],
  ["is typing", () => (mockPhone.keyboard = 300)],
  ["has attached a photo", () => (mockPhone.attached = true)],
  ["reduces motion", () => (mockPhone.still = true)],
  ["saves power", () => (mockPhone.lowPower = true)],
])("keeps the box's own words for someone who %s", async (_label, set) => {
  set();
  await launch();
  expect(await shown(6_000)).toEqual(new Set([ASK]));
});

it("types nothing in a chat", async () => {
  homeOnScreen.set(false);
  await launch();
  expect(await shown(6_000)).toEqual(new Set(["Reply to Raylem"]));
});

it("stops at once when the box is tapped, and starts afresh after", async () => {
  const view = await launch();
  await pass(2_000);
  expect(words()).not.toBe(ASK);
  mockPhone.keyboard = 300;
  await view.rerender(<ComposerPlaceholder bottom={0} hasAttachment={mockPhone.attached} />);
  expect(words()).toBe(ASK);
  mockPhone.keyboard = 0;
  await view.rerender(<ComposerPlaceholder bottom={0} hasAttachment={mockPhone.attached} />);
  expect(words()).toBe(ASK);
  await pass(1_700);
  expect(mockEnglish[EXAMPLE_KEYS[0]].startsWith(words())).toBe(true);
});

it("is over for good once a chat exists, even if every chat is deleted later", async () => {
  await launch();
  await act(async () => mockSetList({ chats: 1, fetched: true }));
  await act(async () => mockSetList({ chats: 0, fetched: true }));
  expect(await shown(6_000)).toEqual(new Set([ASK]));
});

it("is over for good after a new chat's first reply, after a relaunch too", async () => {
  const view = await launch();
  await act(async () => emitAppEvent("chatTitleArrived", { chatId: "c1", title: "Fractions" }));
  await view.unmount();
  await launch();
  expect(await shown(6_000)).toEqual(new Set([ASK]));
});
