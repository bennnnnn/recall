import { emitAppEvent } from "@/lib/appEvents";

import {
  clearAllCachedChatMessages,
  cachedChatPageFetchedAt,
  clearCachedChatMessages,
  isCachedChatPageFresh,
  keepCachedChatPage,
  markCachedChatPageStale,
  markCachedChatPagesStale,
  patchCachedChatMessage,
  peekCachedChatPage,
  readCachedChatMessages,
  sweepCachedChatPages,
  writeCachedChatMessages,
} from "@/features/chat/model/messageCache";
import { isSettledThread } from "@/features/chat/model/historyWindow";
import { noteChatPageRead } from "@/features/chat/model/pageReads";
import { beginOutage, readStamp } from "@/lib/network/outage";
import type { Message } from "@/lib/api";
import {
  deleteAsync,
  getInfoAsync,
  readAsStringAsync,
  readDirectoryAsync,
  writeAsStringAsync,
} from "expo-file-system/legacy";

jest.mock("expo-file-system/legacy", () => ({
  cacheDirectory: "/mock-cache/",
  getInfoAsync: jest.fn(),
  makeDirectoryAsync: jest.fn(),
  readAsStringAsync: jest.fn(),
  writeAsStringAsync: jest.fn(),
  deleteAsync: jest.fn(),
  readDirectoryAsync: jest.fn(async () => []),
}));

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => mockSession }));
let mockSession = 0;
const mockIdle: (() => void)[] = [];
jest.mock("@/lib/scheduleIdle", () => ({
  scheduleIdleTask: (task: () => void) => {
    mockIdle.push(task);
    return () => { mockIdle.splice(mockIdle.indexOf(task), 1); };
  },
}));

const messages: Message[] = [
  { id: "m1", role: "user", content: "Hi", model: null, created_at: "2026-01-01T00:00:00Z" },
];

// Chats the server made: only a server id names a page file.
const CHAT_1 = "6f1c2b9e-0d7a-4b8e-9c3f-1a2b3c4d5e01";
const CHAT_2 = "6f1c2b9e-0d7a-4b8e-9c3f-1a2b3c4d5e02";
const CHAT_3 = "6f1c2b9e-0d7a-4b8e-9c3f-1a2b3c4d5e03";

// A chat link's id was a file path: `..%2F..%2Fcached-user` reached the account's other files
// (pre-launch review B1). Whatever a link wrote, no file outside chat-pages/ is touched.
describe("chat page files take only a server id", () => {
  const LINK_IDS = ["../cached-user", "../../Documents/installation-id", "..", ".", "", "chat-1", `${CHAT_1}/../x`, "a%2F..%2Fb"];

  beforeEach(() => {
    jest.clearAllMocks();
    (getInfoAsync as jest.Mock).mockResolvedValue({ exists: true });
    (readAsStringAsync as jest.Mock).mockResolvedValue(
      JSON.stringify({ messages, has_more: false, cached_at: "2026-01-01T00:00:00Z" }),
    );
  });

  it.each(LINK_IDS)("reads, writes, patches and deletes no file for %j", async (id) => {
    await expect(readCachedChatMessages(id)).resolves.toBeNull();
    await writeCachedChatMessages(id, messages, false);
    await patchCachedChatMessage(id, "m1", { content: "x" });
    await clearCachedChatMessages(id);
    const touched = [getInfoAsync, readAsStringAsync, writeAsStringAsync, deleteAsync]
      .flatMap((fn) => (fn as jest.Mock).mock.calls.map(([path]) => String(path)))
      .filter((path) => path !== "/mock-cache/chat-pages/");
    expect(touched).toEqual([]);
  });
});

describe("chatMessageCache", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockSession = 0;
  });

  it("returns null when cache file is missing", async () => {
    (getInfoAsync as jest.Mock).mockResolvedValue({ exists: false });
    await expect(readCachedChatMessages(CHAT_1)).resolves.toBeNull();
  });

  it("reads cached messages when present", async () => {
    (getInfoAsync as jest.Mock).mockResolvedValue({ exists: true });
    (readAsStringAsync as jest.Mock).mockResolvedValue(
      JSON.stringify({ messages, has_more: false, cached_at: "2026-01-01T00:00:00Z" }),
    );
    await expect(readCachedChatMessages(CHAT_1)).resolves.toEqual({
      messages,
      has_more: false,
      cached_at: "2026-01-01T00:00:00Z",
    });
  });

  it("writes cached messages to disk", async () => {
    (getInfoAsync as jest.Mock).mockResolvedValue({ exists: true });
    await writeCachedChatMessages(CHAT_1, messages, true);
    expect(writeAsStringAsync).toHaveBeenCalledWith(
      `/mock-cache/chat-pages/${CHAT_1}.json`,
      expect.stringContaining('"has_more":true'),
    );
  });

  it("clears cached messages", async () => {
    await clearCachedChatMessages(CHAT_1);
    expect(deleteAsync).toHaveBeenCalledWith(`/mock-cache/chat-pages/${CHAT_1}.json`, {
      idempotent: true,
    });
  });

  it("forgets a chat whose photo the gallery deleted (ARCH-10)", async () => {
    emitAppEvent("attachmentDeleted", { attachmentId: "a1", chatId: CHAT_1 });
    emitAppEvent("attachmentDeleted", { attachmentId: "a2", chatId: null });
    await clearCachedChatMessages(CHAT_2);
    expect(deleteAsync).toHaveBeenCalledTimes(2);
    expect(deleteAsync).toHaveBeenNthCalledWith(1, `/mock-cache/chat-pages/${CHAT_1}.json`, { idempotent: true });
  });

  it("forgets the threads of deleted chats, one deleted in Settings too", async () => {
    emitAppEvent("chatsDeleted", { chatIds: [CHAT_1, CHAT_2] });
    await clearCachedChatMessages(CHAT_3);
    expect(deleteAsync).toHaveBeenCalledTimes(3);
    expect(deleteAsync).toHaveBeenNthCalledWith(1, `/mock-cache/chat-pages/${CHAT_1}.json`, { idempotent: true });
    expect(deleteAsync).toHaveBeenNthCalledWith(2, `/mock-cache/chat-pages/${CHAT_2}.json`, { idempotent: true });
  });

  it("forgets every saved thread when every chat is deleted (Settings' Delete all chats)", async () => {
    (getInfoAsync as jest.Mock).mockResolvedValue({ exists: true });
    keepCachedChatPage(CHAT_1, messages, false, Date.now());
    emitAppEvent("chatsDeleted", { chatIds: "all" });
    for (let i = 0; i < 10; i++) await Promise.resolve();
    expect(peekCachedChatPage(CHAT_1)).toBeNull();
    expect(deleteAsync).toHaveBeenCalledWith("/mock-cache/chat-pages/", { idempotent: true });
  });

  it("patches one cached message without dropping has_more", async () => {
    (getInfoAsync as jest.Mock).mockResolvedValue({ exists: true });
    (readAsStringAsync as jest.Mock).mockResolvedValue(
      JSON.stringify({
        messages: [
          { id: "m1", role: "assistant", content: "old", model: null, created_at: "2026-01-01T00:00:00Z" },
        ],
        has_more: true,
        cached_at: "2026-01-01T00:00:00.000Z",
      }),
    );
    await patchCachedChatMessage(CHAT_1, "m1", { content: "new" });
    expect(writeAsStringAsync).toHaveBeenCalledWith(
      `/mock-cache/chat-pages/${CHAT_1}.json`,
      expect.stringContaining('"content":"new"'),
    );
    expect(writeAsStringAsync).toHaveBeenCalledWith(
      `/mock-cache/chat-pages/${CHAT_1}.json`,
      expect.stringContaining('"has_more":true'),
    );
  });

  it("parses cached_at for the silent-refetch stale window", () => {
    expect(cachedChatPageFetchedAt({ cached_at: "2026-01-01T00:00:00.000Z" })).toBe(
      Date.parse("2026-01-01T00:00:00.000Z"),
    );
    expect(cachedChatPageFetchedAt({ cached_at: "nope" })).toBeUndefined();
    expect(cachedChatPageFetchedAt(null)).toBeUndefined();
  });
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

describe("saved history invalidation", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockSession = 0;
    (getInfoAsync as jest.Mock).mockResolvedValue({ exists: true });
    (writeAsStringAsync as jest.Mock).mockResolvedValue(undefined);
    (deleteAsync as jest.Mock).mockResolvedValue(undefined);
  });

  it.each([false, true])("does not recreate a cleared cache while preparing a write (all: %s)", async (all) => {
    const info = deferred<{ exists: boolean }>();
    (getInfoAsync as jest.Mock).mockReturnValueOnce(info.promise);
    const writing = writeCachedChatMessages(CHAT_1, messages, false);
    await Promise.resolve();
    const clearing = all ? clearAllCachedChatMessages() : clearCachedChatMessages(CHAT_1);
    info.resolve({ exists: true });
    await Promise.all([writing, clearing]);
    expect(writeAsStringAsync).not.toHaveBeenCalled();
    expect(deleteAsync).toHaveBeenCalled();
  });

  it("orders deletion after an already-started disk write", async () => {
    const disk = deferred<void>();
    (writeAsStringAsync as jest.Mock).mockReturnValueOnce(disk.promise);
    const writing = writeCachedChatMessages(CHAT_1, messages, false);
    for (let i = 0; i < 10; i++) await Promise.resolve();
    expect(writeAsStringAsync).toHaveBeenCalled();
    const clearing = clearCachedChatMessages(CHAT_1);
    await Promise.resolve();
    expect(deleteAsync).not.toHaveBeenCalled();
    disk.resolve();
    await Promise.all([writing, clearing]);
    expect(deleteAsync).toHaveBeenCalled();
  });

  it("discards a read that finishes after the chat cache is cleared", async () => {
    const disk = deferred<string>();
    (readAsStringAsync as jest.Mock).mockReturnValueOnce(disk.promise);
    const reading = readCachedChatMessages(CHAT_1);
    await Promise.resolve();
    const clearing = clearCachedChatMessages(CHAT_1);
    disk.resolve(JSON.stringify({ messages, has_more: false, cached_at: "2026-01-01" }));
    await expect(reading).resolves.toBeNull();
    await clearing;
  });

  it("discards writes from a session that ended during file preparation", async () => {
    const info = deferred<{ exists: boolean }>();
    (getInfoAsync as jest.Mock).mockReturnValueOnce(info.promise);
    const writing = writeCachedChatMessages(CHAT_1, messages, false);
    await Promise.resolve();
    mockSession++;
    info.resolve({ exists: true });
    await writing;
    expect(writeAsStringAsync).not.toHaveBeenCalled();
  });

  it("does not let an older message patch overwrite a newer fetched page", async () => {
    const disk = deferred<string>();
    (readAsStringAsync as jest.Mock).mockReturnValueOnce(disk.promise);
    const patching = patchCachedChatMessage(CHAT_1, "m1", { content: "Patched" });
    for (let i = 0; i < 10; i++) await Promise.resolve();
    const latest = [...messages, { ...messages[0], id: "m2", content: "Latest saved reply" }];
    const writing = writeCachedChatMessages(CHAT_1, latest, false);
    disk.resolve(JSON.stringify({ messages, has_more: true, cached_at: "2026-01-01" }));
    await Promise.all([patching, writing]);
    const writes = (writeAsStringAsync as jest.Mock).mock.calls;
    expect(JSON.parse(writes[writes.length - 1][1]).messages).toEqual(latest);
  });

  it("preserves the page fetch time when patching one message", async () => {
    (readAsStringAsync as jest.Mock).mockResolvedValue(JSON.stringify({
      messages, has_more: true, cached_at: "2026-01-01T00:00:00Z",
    }));
    await patchCachedChatMessage(CHAT_1, "m1", { content: "Updated" });
    expect(JSON.parse((writeAsStringAsync as jest.Mock).mock.calls[0][1])).toEqual({
      messages: [{ ...messages[0], content: "Updated" }], has_more: true,
      cached_at: "2026-01-01T00:00:00Z",
    });
  });
});

const uuid = (n: number) => `0190a000-0000-7000-8000-${String(n).padStart(12, "0")}`;
const row = (id: string, role: Message["role"], extra: Partial<Message> = {}): Message => ({
  id, role, content: id, model: null, created_at: "2026-01-01T00:00:00Z", ...extra,
});
const turn = (n: number): Message[] => [row(uuid(2 * n), "user"), row(uuid(2 * n + 1), "assistant")];
const FETCHED = Date.parse("2026-01-01T00:00:00Z");

describe("kept chat pages", () => {
  let now = FETCHED;
  beforeEach(async () => {
    jest.clearAllMocks();
    mockSession = 0;
    mockIdle.length = 0;
    now = FETCHED;
    jest.spyOn(Date, "now").mockImplementation(() => now);
    (getInfoAsync as jest.Mock).mockResolvedValue({ exists: true });
    (writeAsStringAsync as jest.Mock).mockResolvedValue(undefined);
    await clearAllCachedChatMessages();
  });
  afterEach(() => jest.restoreAllMocks());

  it("keeps the shown thread at once and writes it to the file when idle", async () => {
    keepCachedChatPage(CHAT_1, turn(1), false, FETCHED);
    expect(peekCachedChatPage(CHAT_1)).toEqual({
      messages: turn(1), has_more: false, cached_at: "2026-01-01T00:00:00.000Z",
    });
    expect(writeAsStringAsync).not.toHaveBeenCalled();
    mockIdle.splice(0).forEach((task) => task());
    for (let i = 0; i < 10; i++) await Promise.resolve();
    expect((writeAsStringAsync as jest.Mock).mock.calls[0][0]).toBe(`/mock-cache/chat-pages/${CHAT_1}.json`);
    expect(JSON.parse((writeAsStringAsync as jest.Mock).mock.calls[0][1])).toEqual({
      messages: turn(1), has_more: false, cached_at: "2026-01-01T00:00:00.000Z",
    });
  });

  it("drops list keys and a saved row's local preview, but keeps a sent bubble's", () => {
    const sent = row("local-1", "user", { local_image_uri: "file:///photo.jpg", renderKey: "local-1" });
    const reply = row(uuid(2), "assistant", { renderKey: "stream-1" });
    const saved = row(uuid(1), "user", { local_image_uri: "file:///old.jpg" });
    keepCachedChatPage(CHAT_1, [saved, row(uuid(3), "assistant"), sent, reply], false, FETCHED);
    expect(peekCachedChatPage(CHAT_1)?.messages).toEqual([
      row(uuid(1), "user"),
      row(uuid(3), "assistant"),
      row("local-1", "user", { local_image_uri: "file:///photo.jpg" }),
      row(uuid(2), "assistant"),
    ]);
  });

  it("keeps the newest page, starting on a saved row so Load earlier has a cursor", () => {
    const thread = Array.from({ length: 21 }, (_, n) => [row(`local-${n}`, "user"), row(uuid(n), "assistant")]).flat();
    keepCachedChatPage(CHAT_1, thread, false, FETCHED);
    const page = peekCachedChatPage(CHAT_1);
    expect(page?.has_more).toBe(true);
    expect(page?.messages[0].id).toBe(uuid(0));
    expect(page?.messages).toHaveLength(41);
  });

  it("is fresh for a reopen inside the stale window only", () => {
    keepCachedChatPage(CHAT_1, turn(1), false, FETCHED, "2026-01-01T00:00:00Z");
    now = FETCHED + 19_000;
    expect(isCachedChatPageFresh(CHAT_1, "2026-01-01T00:00:00Z")).toBe(true);
    expect(isCachedChatPageFresh(CHAT_1, "2026-01-01T00:00:05Z")).toBe(false);
    now = FETCHED + 20_000;
    expect(isCachedChatPageFresh(CHAT_1, "2026-01-01T00:00:00Z")).toBe(false);
  });

  // Review 2026-11-09: reopened within the stale window, the kept page painted a reply still
  // waiting for a photo its closed socket would never bring, and nothing read the chat.
  it("is not fresh while a reply on it waits for its photo", () => {
    const waiting = [turn(1)[0], { ...turn(1)[1], photo_pending_until: FETCHED + 20_000 }];
    keepCachedChatPage(CHAT_1, waiting, false, FETCHED);
    expect(isCachedChatPageFresh(CHAT_1, undefined)).toBe(false);
    keepCachedChatPage(CHAT_1, turn(1), false, FETCHED);
    expect(isCachedChatPageFresh(CHAT_1, undefined)).toBe(true);
  });

  it("is not fresh after the clock is set back", () => {
    keepCachedChatPage(CHAT_1, turn(1), false, FETCHED, "2026-01-01T00:00:00Z");
    now = FETCHED - 60 * 60_000;
    expect(isCachedChatPageFresh(CHAT_1, "2026-01-01T00:00:00Z")).toBe(false);
  });

  it("is not fresh once a turn started or the app went to the background", () => {
    keepCachedChatPage(CHAT_1, turn(1), false, FETCHED);
    keepCachedChatPage(CHAT_2, turn(2), false, FETCHED);
    markCachedChatPageStale(CHAT_1);
    expect(isCachedChatPageFresh(CHAT_1, undefined)).toBe(false);
    expect(isCachedChatPageFresh(CHAT_2, undefined)).toBe(true);
    markCachedChatPagesStale();
    expect(isCachedChatPageFresh(CHAT_2, undefined)).toBe(false);
    expect(peekCachedChatPage(CHAT_2)?.messages).toEqual(turn(2));
  });

  // A Live Talk turn of a call left behind: speech announces it, and the chat's next open reads.
  it("is not fresh once another feature says the chat changed while it was off screen", () => {
    keepCachedChatPage(CHAT_1, turn(1), false, FETCHED);
    keepCachedChatPage(CHAT_2, turn(2), false, FETCHED);
    emitAppEvent("chatPageStale", { chatId: CHAT_1 });
    expect(isCachedChatPageFresh(CHAT_1, undefined)).toBe(false);
    expect(isCachedChatPageFresh(CHAT_2, undefined)).toBe(true);
  });

  it("stays stale after the background until a read made after it, whatever changes here", () => {
    keepCachedChatPage(CHAT_1, turn(1), false, FETCHED);
    now = FETCHED + 1_000;
    markCachedChatPagesStale();
    now = FETCHED + 2_000;
    // A thumbs-up on the reply changes the thread, but no read since the background backs it.
    keepCachedChatPage(CHAT_1, [turn(1)[0], { ...turn(1)[1], feedback: "up" }], false, FETCHED);
    expect(isCachedChatPageFresh(CHAT_1, undefined)).toBe(false);
    keepCachedChatPage(CHAT_1, [...turn(1), ...turn(2)], false, FETCHED + 1_500);
    expect(isCachedChatPageFresh(CHAT_1, undefined)).toBe(true);
  });

  it("never keeps a thread that shows a row twice, and leaves the page stale", () => {
    keepCachedChatPage(CHAT_1, turn(1), false, FETCHED);
    keepCachedChatPage(CHAT_1, [...turn(1), ...turn(2), { ...turn(2)[1] }], false, FETCHED);
    expect(peekCachedChatPage(CHAT_1)?.messages).toEqual(turn(1));
    expect(isCachedChatPageFresh(CHAT_1, undefined)).toBe(false);
  });

  it("keeps a sent picture's preview in memory but never in the file", async () => {
    const sent = row("local-1", "user", { local_image_uri: "file:///picked.jpg" });
    const file = row("local-2", "user", {
      local_file_uri: "file:///picked.pdf", local_file_name: "notes.pdf", local_file_content_type: "application/pdf",
    });
    keepCachedChatPage(CHAT_1, [sent, row(uuid(1), "assistant"), file, row(uuid(2), "assistant")], false, FETCHED);
    expect(peekCachedChatPage(CHAT_1)?.messages[0].local_image_uri).toBe("file:///picked.jpg");
    mockIdle.splice(0).forEach((task) => task());
    for (let i = 0; i < 10; i++) await Promise.resolve();
    const written = JSON.parse((writeAsStringAsync as jest.Mock).mock.calls[0][1]).messages as Message[];
    expect(written[0]).toEqual(row("local-1", "user"));
    expect(written[2]).toEqual(row("local-2", "user", {
      local_file_name: "notes.pdf", local_file_content_type: "application/pdf",
    }));
  });

  it("does not make a page fresher when the same thread is kept again", () => {
    keepCachedChatPage(CHAT_1, turn(1), false, FETCHED);
    now = FETCHED + 15_000;
    keepCachedChatPage(CHAT_1, turn(1).map((message) => ({ ...message, renderKey: "x" })), false, FETCHED);
    now = FETCHED + 21_000;
    expect(isCachedChatPageFresh(CHAT_1, undefined)).toBe(false);
    keepCachedChatPage(CHAT_1, [...turn(1), ...turn(2)], false, FETCHED);
    expect(isCachedChatPageFresh(CHAT_1, undefined)).toBe(true);
  });

  it("forgets kept pages when the chat or every chat is cleared, before any write", async () => {
    keepCachedChatPage(CHAT_1, turn(1), false, FETCHED);
    keepCachedChatPage(CHAT_2, turn(2), false, FETCHED);
    await clearCachedChatMessages(CHAT_1);
    expect(peekCachedChatPage(CHAT_1)).toBeNull();
    expect(peekCachedChatPage(CHAT_2)).not.toBeNull();
    await clearAllCachedChatMessages();
    mockIdle.splice(0).forEach((task) => task());
    expect(peekCachedChatPage(CHAT_2)).toBeNull();
    expect(writeAsStringAsync).not.toHaveBeenCalled();
  });

  it("never shows one account's kept page to the next", () => {
    keepCachedChatPage(CHAT_1, turn(1), false, FETCHED);
    mockSession++;
    expect(peekCachedChatPage(CHAT_1)).toBeNull();
    expect(isCachedChatPageFresh(CHAT_1, undefined)).toBe(false);
  });

  it("patches a kept page with a saved edit", async () => {
    keepCachedChatPage(CHAT_1, turn(1), false, FETCHED);
    await patchCachedChatMessage(CHAT_1, uuid(3), { content: "Edited" });
    expect(peekCachedChatPage(CHAT_1)?.messages[1].content).toBe("Edited");
  });
});

describe("isSettledThread", () => {
  it.each([
    ["saved rows", [...turn(1)], true],
    ["a sent message its saved reply confirms", [row("local-1", "user"), row(uuid(1), "assistant")], true],
    ["a reply still streaming", [row("local-1", "user"), row("streaming", "assistant")], false],
    ["a sent message without a reply", [...turn(1), row("local-2", "user")], false],
    ["a stopped reply the server has not confirmed", [row(uuid(1), "user"), row("streamed-1", "assistant")], false],
    ["nothing", [], false],
  ])("%s", (_name, thread, settled) => {
    expect(isSettledThread(thread)).toBe(settled);
  });
});

describe("chat page sweep (LEAK-07)", () => {
  beforeEach(() => jest.clearAllMocks());

  it("keeps the newest 100 chats and none older than 30 days", async () => {
    const now = Date.parse("2026-10-21T00:00:00Z");
    const day = 24 * 60 * 60_000;
    // chat-0 is the newest, then chat-1 and so on; chat-5 was last opened 31 days ago,
    // so the newest 100 are chat-0 to chat-100 without it.
    const names = Array.from({ length: 102 }, (_, index) => `chat-${index}.json`);
    (readDirectoryAsync as jest.Mock).mockResolvedValueOnce(names);
    (getInfoAsync as jest.Mock).mockImplementation(async (path: string) => {
      const index = Number(path.match(/chat-(\d+)\.json$/)?.[1]);
      const age = index === 5 ? 31 * day : index * 60_000;
      return { exists: true, modificationTime: (now - age) / 1000 };
    });
    await sweepCachedChatPages(now);
    const deleted = (deleteAsync as jest.Mock).mock.calls.map(([path]) => path).sort();
    expect(deleted).toEqual([
      "/mock-cache/chat-pages/chat-101.json",
      "/mock-cache/chat-pages/chat-5.json",
    ]);
  });
});

// Review of #3190: a page kept before the connection was lost showed on reopen with no read,
// within the stale window, though another device may have written meanwhile. Last in the file:
// the outage it begins stays begun.
describe("kept chat pages after an outage", () => {
  it("is no longer fresh for a reopen once the connection was lost after its read", async () => {
    let now = FETCHED;
    jest.spyOn(Date, "now").mockImplementation(() => now);
    mockSession = 0;
    await clearAllCachedChatMessages();
    keepCachedChatPage(CHAT_1, turn(1), false, FETCHED, "2026-01-01T00:00:00Z");
    noteChatPageRead(CHAT_1, readStamp());
    now = FETCHED + 1_000;
    expect(isCachedChatPageFresh(CHAT_1, "2026-01-01T00:00:00Z")).toBe(true);
    beginOutage();
    expect(isCachedChatPageFresh(CHAT_1, "2026-01-01T00:00:00Z")).toBe(false);
    noteChatPageRead(CHAT_1, readStamp());
    expect(isCachedChatPageFresh(CHAT_1, "2026-01-01T00:00:00Z")).toBe(true);
  });
});
