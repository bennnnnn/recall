import {
  clearAllCachedChatMessages,
  keepCachedChatPage,
  shouldSkipChatPageRead,
} from "@/features/chat/model/messageCache";
import { chatPageReadAt, noteChatPageRead, PAGE_READS_KEPT, pageReadAfterLoss } from "@/features/chat/model/pageReads";
import { beginOutage, outageNumber } from "@/lib/network/recovery";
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
  noteChatPageRead("a");
  jest.advanceTimersByTime(19_000);
  expect(await shouldSkipChatPageRead("a")).toBe(true);
  expect(await shouldSkipChatPageRead("a", true)).toBe(false);
  jest.advanceTimersByTime(1_000);
  expect(await shouldSkipChatPageRead("a")).toBe(false);

  noteChatPageRead("b");
  mockSession = 2;
  expect(await shouldSkipChatPageRead("b")).toBe(false);
  expect(chatPageReadAt("b")).toBeUndefined();
});

it("forgets every read when the cached threads are cleared at sign-out", async () => {
  noteChatPageRead("d");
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
    noteChatPageRead("first", 1);
    noteChatPageRead("kept", 2);
    for (let i = 0; i < PAGE_READS_KEPT - 2; i += 1) noteChatPageRead(`chat-${i}`, 3);
    noteChatPageRead("kept", 4);
    noteChatPageRead("newest", 5);
    expect(chatPageReadAt("first")).toBeUndefined();
    expect(chatPageReadAt("kept")).toBe(4);
    expect(chatPageReadAt("newest")).toBe(5);
    expect(chatPageReadAt("chat-0")).toBe(3);
  });
});

// Review of #3190: a page read in the same millisecond the connection is lost predates the loss;
// the outage number, not the clock, tells them apart, so the reconnect still reads the page.
it("never counts a page read the same millisecond as the loss after it as read since", () => {
  const lostAt = 1_000_000;
  const now = jest.spyOn(Date, "now").mockReturnValue(lostAt);
  try {
    noteChatPageRead("same-ms");
    const sentIn = outageNumber(); // A page sent now, before the loss...
    beginOutage(); // The loss, as reportDisconnected records it, in the same millisecond.
    expect(pageReadAfterLoss("same-ms", lostAt)).toBe(false);
    noteChatPageRead("sent-before", lostAt, sentIn); // ...landing after it.
    expect(pageReadAfterLoss("sent-before", lostAt)).toBe(false);
    noteChatPageRead("same-ms"); // Read again after the loss, still in that millisecond.
    expect(pageReadAfterLoss("same-ms", lostAt)).toBe(true);
  } finally {
    now.mockRestore();
  }
});
