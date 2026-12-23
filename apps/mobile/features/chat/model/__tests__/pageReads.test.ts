import {
  clearAllCachedChatMessages,
  keepCachedChatPage,
  shouldSkipChatPageRead,
} from "@/features/chat/model/messageCache";
import { chatPageReadAt, noteChatPageRead, PAGE_READS_KEPT, pageReadAfterLoss } from "@/features/chat/model/pageReads";
import { beginOutage, readStamp } from "@/lib/network/outage";
import type { Message } from "@/lib/api";

jest.mock("expo-file-system/legacy", () => ({ cacheDirectory: null }));
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => mockSession }));
let mockSession = 1;

const row = (id: string): Message => ({
  id, role: "user", content: "Hi", model: null, created_at: "2026-10-24T12:00:00Z",
} as Message);
const SAVED = "00000000-0000-4000-8200-000000000001";

beforeEach(() => {
  jest.useFakeTimers();
  jest.setSystemTime(Date.parse("2026-10-24T12:00:00Z"));
});
afterEach(() => jest.useRealTimers());

it("counts a read of the chat's page within the stale window, any path's, by this sign-in only", async () => {
  noteChatPageRead("a", readStamp());
  jest.advanceTimersByTime(19_000);
  expect(await shouldSkipChatPageRead("a")).toBe(true);
  expect(await shouldSkipChatPageRead("a", true)).toBe(false);
  jest.advanceTimersByTime(1_000);
  expect(await shouldSkipChatPageRead("a")).toBe(false);

  noteChatPageRead("b", readStamp());
  mockSession = 2;
  expect(await shouldSkipChatPageRead("b")).toBe(false);
  expect(chatPageReadAt("b")).toBeUndefined();
});

it("forgets every read when the cached threads are cleared at sign-out", async () => {
  noteChatPageRead("d", readStamp());
  expect(chatPageReadAt("d")).toBe(Date.now());
  await clearAllCachedChatMessages();
  expect(chatPageReadAt("d")).toBeUndefined();
});

it("counts the page kept for the chat as this sign-in's read then", async () => {
  const since = Date.now();
  jest.advanceTimersByTime(1_000);
  keepCachedChatPage("c", [row(SAVED)], false, Date.now());
  expect(chatPageReadAt("c")).toBeUndefined();
  expect(await shouldSkipChatPageRead("c")).toBe(true);
  expect(chatPageReadAt("c")).toBe(since + 1_000);
});

describe("the chats whose read is kept", () => {
  it("keeps the most recently read, a chat read again counting as new", () => {
    noteChatPageRead("first", { at: 1, outage: 0 });
    noteChatPageRead("kept", { at: 2, outage: 0 });
    for (let i = 0; i < PAGE_READS_KEPT - 2; i += 1) noteChatPageRead(`chat-${i}`, { at: 3, outage: 0 });
    noteChatPageRead("kept", { at: 4, outage: 0 });
    noteChatPageRead("newest", { at: 5, outage: 0 });
    expect(chatPageReadAt("first")).toBeUndefined();
    expect(chatPageReadAt("kept")).toBe(4);
    expect(chatPageReadAt("newest")).toBe(5);
    expect(chatPageReadAt("chat-0")).toBe(3);
  });
});

// Review of #3190: a page read in the same millisecond the connection is lost predates the loss;
// the outage number, not the clock, tells them apart, so the reconnect still reads the page.
it("never counts a page read the same millisecond as the loss after it as read since", () => {
  const now = jest.spyOn(Date, "now").mockReturnValue(1_000_000);
  try {
    noteChatPageRead("same-ms", readStamp());
    const sent = readStamp(); // A page sent now, before the loss...
    beginOutage(); // The loss, as reportDisconnected records it, in the same millisecond.
    expect(pageReadAfterLoss("same-ms")).toBe(false);
    noteChatPageRead("sent-before", sent); // ...landing after it.
    expect(pageReadAfterLoss("sent-before")).toBe(false);
    noteChatPageRead("same-ms", readStamp()); // Read again after the loss, still in that millisecond.
    expect(pageReadAfterLoss("same-ms")).toBe(true);
  } finally {
    now.mockRestore();
  }
});

// Review of #3190: a read sent before one already noted, landing after it, put its older
// stamp in place, and the next return read the chat again for nothing.
it("keeps the later read noted when an earlier one lands after it", () => {
  const early = readStamp();
  jest.advanceTimersByTime(1_000);
  noteChatPageRead("late", readStamp());
  noteChatPageRead("late", early);
  expect(chatPageReadAt("late")).toBe(early.at + 1_000);
  const before = readStamp();
  beginOutage();
  noteChatPageRead("across", readStamp());
  noteChatPageRead("across", before);
  expect(pageReadAfterLoss("across")).toBe(true);
});

// Review of #3190: within the stale window, a page read before the connection was lost was
// taken as current, and the return's read skipped the chat.
it("reads again within the stale window a page read before the connection was lost", async () => {
  noteChatPageRead("window", readStamp());
  jest.advanceTimersByTime(1_000);
  beginOutage();
  expect(await shouldSkipChatPageRead("window")).toBe(false);
  noteChatPageRead("window", readStamp());
  expect(await shouldSkipChatPageRead("window")).toBe(true);
});

// Review of #3190: the page kept for a chat counts as its read only when it was written after the
// connection was last lost; one kept before it holds a page another device may have changed.
it("reads again a chat whose kept page was written before the connection was lost", async () => {
  keepCachedChatPage("kept-before", [row(SAVED)], false, Date.now());
  jest.advanceTimersByTime(1_000);
  beginOutage();
  expect(await shouldSkipChatPageRead("kept-before")).toBe(false);
  expect(chatPageReadAt("kept-before")).toBeUndefined();
  jest.advanceTimersByTime(1_000);
  keepCachedChatPage("kept-before", [row(SAVED)], false, Date.now());
  expect(await shouldSkipChatPageRead("kept-before")).toBe(true);
});
