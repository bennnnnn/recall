import { api } from "@/lib/api";
import {
  allArchivedListed,
  chatListPageStartsForTest,
  chatListRowsRemoved,
  fetchChatList,
  forgetAllChats,
  forgetDeletedChat,
  isChatListDropped,
  fetchMoreArchivedChats,
  fetchOlderChats,
  getCachedChat,
  getCachedChats,
  getCachedChatList,
  getFetchedChat,
  peekCreatedChat,
  rememberCreatedChat,
  getChatListFetchedAt,
  invalidateChatListCache,
  isChatListFresh,
  restoreChatList,
  seedChatListCacheForTest,
  updateChatListCache,
} from "@/features/chat/model/chatListCache";
import { clearStoredChatList, writeStoredChatList } from "@/features/chat/model/chatListFile";
import { registerNewChat, setActiveChatIdGlobal } from "@/features/chat/drawer/drawer";
import { insertChatIntoGroups } from "@/features/chat/drawer/drawerChatList";
import { onAppEvent } from "@/lib/appEvents";
import {
  markChatHasAssistant,
  shouldProbePreviousChat,
} from "@/features/chat/model/draftLogic";
import type { ChatList } from "@/lib/api";
import { allChatsFromGroups, patchChatListGroupsMany, removeChatFromGroups } from "@/features/chat/model/listSections";

jest.mock("@/lib/api", () => ({
  api: {
    listChats: jest.fn(),
    listOlderChats: jest.fn(),
    listArchivedChats: jest.fn(),
  },
}));

const mockStored = new Map<string, ChatList>();
jest.mock("@/features/chat/model/chatListFile", () => ({
  readStoredChatList: jest.fn(async (userId: string) => mockStored.get(userId) ?? null),
  writeStoredChatList: jest.fn(async (userId: string, list: ChatList) => { mockStored.set(userId, list); }),
  clearStoredChatList: jest.fn(async () => { mockStored.clear(); }),
}));
const mockIdle: (() => void)[] = [];
jest.mock("@/lib/scheduleIdle", () => ({
  scheduleIdleTask: (task: () => void) => { mockIdle.push(task); return () => {}; },
}));

let mockSession = 0;
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: () => mockSession,
  requireTokenSession: jest.fn(),
  SessionChangedError: class SessionChangedError extends Error {},
}));
const listChats = api.listChats as jest.Mock;

/** The server lists chats newest first: "c2" is older than "c1". */
const dated = (id: string) => new Date(Date.UTC(2026, 0, 1) - Number(id.replace(/\D/g, "")) * 1000).toISOString();

const sample: ChatList = {
  pinned: [],
  today: [
    {
      id: "c1",
      title: "Hello",
      model: "free-chat",
      pinned: false,
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    },
  ],
  yesterday: [],
  last_7_days: [],
  this_month: [],
  older: [],
  archived: [],
};

describe("chatListCache", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockSession = 0;
    invalidateChatListCache();
  });

  it("returns cached list without refetching when fresh", async () => {
    seedChatListCacheForTest(sample);
    expect(isChatListFresh()).toBe(true);
    expect(getCachedChatList()).toEqual(sample);
    expect(getChatListFetchedAt()).toEqual(expect.any(Number));

    const result = await fetchChatList("token");
    expect(result).toEqual({ data: sample, error: null });
    expect(listChats).not.toHaveBeenCalled();
  });

  it("dedupes concurrent fetches", async () => {
    let resolveFetch!: (value: ChatList) => void;
    listChats.mockReturnValue(
      new Promise((resolve) => {
        resolveFetch = resolve;
      }),
    );

    const first = fetchChatList("token", { force: true });
    const second = fetchChatList("token", { force: true });
    resolveFetch(sample);

    const [a, b] = await Promise.all([first, second]);
    expect(a).toEqual({ data: sample, error: null });
    expect(b).toEqual({ data: sample, error: null });
    expect(listChats).toHaveBeenCalledTimes(1);
  });

  it("remembers the POST /chats body until logout invalidates", () => {
    rememberCreatedChat(sample.today[0]);
    expect(peekCreatedChat("c1")?.title).toBe("Hello");
    expect(peekCreatedChat("other")).toBeUndefined();
    invalidateChatListCache();
    expect(peekCreatedChat("c1")).toBeUndefined();
  });

  it("clears known-assistant chats on logout invalidate", () => {
    markChatHasAssistant("c1");
    expect(
      shouldProbePreviousChat({ chatId: "c1", messagesHadAssistant: false }),
    ).toBe(false);
    invalidateChatListCache();
    expect(
      shouldProbePreviousChat({ chatId: "c1", messagesHadAssistant: false }),
    ).toBe(true);
  });

  it("finds a drawer row without another GET /chats/{id}", () => {
    seedChatListCacheForTest({
      ...sample,
      archived: [
        {
          id: "old",
          title: "Archived",
          model: "free-chat",
          pinned: false,
          archived: true,
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
        },
      ],
    });
    expect(getCachedChat("c1")?.title).toBe("Hello");
    expect(getCachedChat("old")?.archived).toBe(true);
    expect(getCachedChat("missing")).toBeUndefined();
  });

  it("finds many drawer rows in one read, the first row of an id winning", () => {
    expect(getCachedChats(["c1"]).size).toBe(0);
    const row = sample.today[0]!;
    seedChatListCacheForTest({ ...sample, pinned: [{ ...row, title: "First" }], older: [{ ...row, title: "Second" }] });
    const found = getCachedChats(["c1", "missing"]);
    expect([...found.keys()]).toEqual(["c1"]);
    expect(found.get("c1")?.title).toBe("First");
  });

  it("normalizes missing archived to an empty array", async () => {
    const { archived: _omit, ...withoutArchived } = sample;
    listChats.mockResolvedValue(withoutArchived);
    const result = await fetchChatList("token", { force: true });
    expect(result.data?.archived).toEqual([]);
  });
});


it("cannot refill an invalidated cache from an older read", async () => {
  invalidateChatListCache();
  let finish!: (value: ChatList) => void;
  listChats.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const old = fetchChatList("token");
  invalidateChatListCache();
  const newList = { ...sample, today: [{ ...sample.today[0], id: "new-account" }] };
  listChats.mockResolvedValueOnce(newList);
  await fetchChatList("new-token");
  finish(sample);
  expect(await old).toEqual({ data: null, error: expect.any(Error) });
  expect(getCachedChatList()).toEqual(newList);
});

it("isolates cached rows, created chat and inflight requests by account session", async () => {
  invalidateChatListCache();
  seedChatListCacheForTest(sample);
  rememberCreatedChat(sample.today[0]);
  let finish!: (value: ChatList) => void;
  listChats.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const old = fetchChatList("token", { force: true });
  mockSession++;
  expect(getCachedChatList()).toBeUndefined();
  expect(peekCreatedChat("c1")).toBeUndefined();
  finish(sample);
  expect(await old).toEqual({ data: null, error: expect.any(Error) });
  expect(getCachedChatList()).toBeUndefined();
});

it("replays local edits on a late list response while retaining other server rows", async () => {
  invalidateChatListCache();
  seedChatListCacheForTest(sample);
  let finish!: (value: ChatList) => void;
  listChats.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const read = fetchChatList("token", { force: true });
  updateChatListCache((groups) => ({ ...groups, today: groups.today.filter((chat) => chat.id !== "c1") }));
  const incoming = { ...sample, today: [...sample.today, { ...sample.today[0], id: "server-new" }] };
  finish(incoming);
  expect((await read).data?.today.map((chat) => chat.id)).toEqual(["server-new"]);
  expect(getCachedChat("c1")).toBeUndefined();
});

it("keeps optimistic first-chat insertion from suppressing the first full list read", async () => {
  // A new session, never read: the first chat is listed before the list is.
  mockSession++;
  expect(updateChatListCache((groups) => ({ ...groups, today: sample.today }))?.today).toEqual(sample.today);
  expect(isChatListFresh()).toBe(false);
  listChats.mockResolvedValueOnce(sample);
  await fetchChatList("token");
  expect(isChatListFresh()).toBe(true);
});


it("makes no list from an edit after a drop, and replays one made during the next read over it", async () => {
  // Built on an empty list, an unarchive left only the chats touched since; built on the rows
  // shown, Delete all brought its chats back (iOS Simulator, 2026-11-07).
  seedChatListCacheForTest(sample);
  await invalidateChatListCache({ rowsRemoved: true });
  const made = { ...sample.today[0], id: "new" };
  const insert = (groups: ChatList) => ({ ...groups, today: [made, ...groups.today] });
  expect(updateChatListCache(insert)).toBeUndefined();
  expect(getCachedChatList()).toBeUndefined();
  expect(getCachedChat("c1")).toBeUndefined();
  let finish!: (value: ChatList) => void;
  listChats.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const read = fetchChatList("token");
  expect(updateChatListCache(insert)).toBeUndefined();
  finish({ ...sample, today: [] });
  expect((await read).data?.today.map((chat) => chat.id)).toEqual(["new"]);
  expect(getCachedChat("c1")).toBeUndefined();
});

it("says the rows shown went with the list only for a change that removed them, until a read", async () => {
  await invalidateChatListCache();
  expect([isChatListDropped(), chatListRowsRemoved()]).toEqual([true, false]);
  await invalidateChatListCache({ rowsRemoved: true });
  expect([isChatListDropped(), chatListRowsRemoved()]).toEqual([true, true]);
  listChats.mockResolvedValueOnce(sample);
  await fetchChatList("token");
  expect([isChatListDropped(), chatListRowsRemoved()]).toEqual([false, false]);
  mockSession++;
  expect([isChatListDropped(), chatListRowsRemoved()]).toEqual([false, false]);
});

it("lets a chat deleted in Settings go as the drawer's delete does, keeping every other row", async () => {
  // Review: an archived chat open under Settings stayed on screen after it was deleted.
  seedChatListCacheForTest(sample);
  const newChat = jest.fn();
  const deleted = jest.fn();
  const stops = [setActiveChatIdGlobal("c1"), registerNewChat(newChat), onAppEvent("chatsDeleted", deleted)];
  await forgetDeletedChat("c1");
  stops.forEach((stop) => stop());
  expect(deleted).toHaveBeenCalledWith({ chatIds: ["c1"] });
  expect(newChat).toHaveBeenCalledWith({ force: true });
  expect([isChatListDropped(), chatListRowsRemoved()]).toEqual([true, false]);
});

it("lets every chat deleted in Settings go as the drawer's delete does: rows, threads and the open chat", async () => {
  // Review: Delete all chats left the open chat painted and its saved thread on the phone.
  seedChatListCacheForTest(sample);
  const newChat = jest.fn();
  const deleted = jest.fn();
  const stops = [setActiveChatIdGlobal("c1"), registerNewChat(newChat), onAppEvent("chatsDeleted", deleted)];
  await forgetAllChats();
  stops.forEach((stop) => stop());
  expect(deleted).toHaveBeenCalledWith({ chatIds: "all" });
  expect(newChat).toHaveBeenCalledWith({ force: true });
  expect([isChatListDropped(), chatListRowsRemoved()]).toEqual([true, true]);
});

it("leaves New chat alone when every chat is deleted with none open", async () => {
  const newChat = jest.fn();
  const stops = [setActiveChatIdGlobal(null), registerNewChat(newChat)];
  await forgetAllChats();
  stops.forEach((stop) => stop());
  expect(newChat).not.toHaveBeenCalled();
});

it("does not return current cached history to a token from an old account", async () => {
  seedChatListCacheForTest(sample);
  const { requireTokenSession } = jest.requireMock("@/lib/auth/session") as { requireTokenSession: jest.Mock };
  requireTokenSession.mockImplementationOnce(() => { throw new Error("old account"); });
  expect(await fetchChatList("old-token")).toEqual({ data: null, error: expect.any(Error) });
  expect(getCachedChatList()).toEqual(sample);
});

const tokenFor = (sub: string) => {
  const encode = (value: unknown) => btoa(JSON.stringify(value)).replace(/=/g, "").replace(/\+/g, "-").replace(/\//g, "_");
  return `${encode({ alg: "HS256" })}.${encode({ sub })}.signature`;
};
const token = tokenFor("user-1");

describe("the list kept on disk", () => {
  const idle = async () => {
    mockIdle.splice(0).forEach((task) => task());
    for (let i = 0; i < 10; i++) await Promise.resolve();
  };

  beforeEach(async () => {
    jest.clearAllMocks();
    mockSession = 0;
    await invalidateChatListCache();
    await idle();
    mockStored.clear();
  });

  it("paints the chats this account had last time until the list is read again", async () => {
    mockStored.set("user-1", sample);
    await expect(restoreChatList(token)).resolves.toBe(true);
    expect(getCachedChatList()).toEqual(sample);
    expect(getCachedChat("c1")?.title).toBe("Hello");
    // Its titles may be old: not fresh, not a read, and not the server's row.
    expect(isChatListFresh()).toBe(false);
    expect(getChatListFetchedAt()).toBeUndefined();
    expect(getFetchedChat("c1")).toBeUndefined();
    listChats.mockResolvedValueOnce(sample);
    await fetchChatList(token);
    expect(listChats).toHaveBeenCalledTimes(1);
    expect(getFetchedChat("c1")?.title).toBe("Hello");
  });

  it("restores nothing over a list already read, for another account, or for an old token", async () => {
    mockStored.set("user-2", sample);
    await expect(restoreChatList(token)).resolves.toBe(false);
    await invalidateChatListCache();
    mockStored.set("user-1", sample);
    const { requireTokenSession } = jest.requireMock("@/lib/auth/session") as { requireTokenSession: jest.Mock };
    requireTokenSession.mockImplementationOnce(() => { throw new Error("old account"); });
    await expect(restoreChatList(token)).resolves.toBe(false);
    await invalidateChatListCache();
    mockStored.set("user-1", sample);
    const read = { ...sample, today: [] };
    seedChatListCacheForTest(read);
    await expect(restoreChatList(token)).resolves.toBe(false);
    expect(getCachedChatList()).toEqual(read);
  });

  it("writes the list it read for this account once idle, and not after sign-out", async () => {
    listChats.mockResolvedValueOnce(sample);
    await fetchChatList(token);
    await idle();
    expect(writeStoredChatList).toHaveBeenCalledWith("user-1", sample);
    (writeStoredChatList as jest.Mock).mockClear();
    updateChatListCache((groups) => ({ ...groups, today: [] }));
    mockSession++;
    await idle();
    expect(writeStoredChatList).not.toHaveBeenCalled();
  });

  it("writes edits made to a restored list, but never a list of edits alone", async () => {
    // A new session, never read: the edit makes a list of its own.
    mockSession++;
    updateChatListCache((groups) => ({ ...groups, today: sample.today }));
    await idle();
    expect(writeStoredChatList).not.toHaveBeenCalled();
    await invalidateChatListCache();
    mockStored.set("user-1", sample);
    await restoreChatList(token);
    await idle();
    expect(writeStoredChatList).not.toHaveBeenCalled();
    updateChatListCache((groups) => ({ ...groups, today: [] }));
    await idle();
    expect(writeStoredChatList).toHaveBeenCalledWith("user-1", { ...sample, today: [] });
  });

  it("forgets the stored list with the cache", async () => {
    await invalidateChatListCache();
    expect(clearStoredChatList).toHaveBeenCalled();
  });

  it("keeps only the first page on disk: older pages read below it write nothing", async () => {
    const page = (from: number, count: number) =>
      Array.from({ length: count }, (_, i) => ({ ...sample.today[0]!, id: `c${from + i}` }));
    const first = page(0, 200);
    (api.listChats as jest.Mock).mockResolvedValueOnce({ ...sample, today: first, next_cursor: "after-200" });
    await fetchChatList(token);
    await idle();
    expect(writeStoredChatList).toHaveBeenCalledTimes(1);
    (writeStoredChatList as jest.Mock).mockClear();

    (api.listOlderChats as jest.Mock).mockResolvedValueOnce({ ...sample, today: [], older: page(200, 200), next_cursor: "after-400" });
    await fetchOlderChats(token);
    await idle();
    expect(getCachedChatList()?.older).toHaveLength(200);
    expect(writeStoredChatList).not.toHaveBeenCalled();

    updateChatListCache((groups) => ({ ...groups, today: [{ ...first[0]!, title: "Renamed" }, ...groups.today.slice(1)] }));
    await idle();
    const written = (writeStoredChatList as jest.Mock).mock.calls[0]?.[1] as ChatList;
    expect(written.today.map((chat) => chat.id)).toEqual(first.map((chat) => chat.id));
    expect(written.today[0]?.title).toBe("Renamed");
    expect(written.older).toEqual([]);
  });
});

describe("older chats (CLAR-12)", () => {
  const row = (id: string) => ({ ...sample.today[0]!, id, title: id, updated_at: dated(id) });
  const listOlderChats = api.listOlderChats as jest.Mock;
  beforeEach(() => { jest.clearAllMocks(); mockSession = 0; invalidateChatListCache(); });

  it("knows whether every archived chat is listed only of a list it read", async () => {
    expect(allArchivedListed()).toBeUndefined();
    mockStored.set("user-1", sample); // the disk's copy: a first page, with no cursor
    await restoreChatList(token);
    expect(getCachedChatList()).toBeDefined();
    expect(allArchivedListed()).toBeUndefined();
    for (const [archived_next_cursor, all] of [["after-50", false], [null, true]] as const) {
      (api.listChats as jest.Mock).mockResolvedValueOnce({ ...sample, archived_next_cursor });
      await fetchChatList("token", { force: true });
      expect(allArchivedListed()).toBe(all);
    }
  });

  it("reads the page after the list's cursor and appends it", async () => {
    seedChatListCacheForTest({ ...sample, older: [row("o1")], next_cursor: "after-o1" });
    listOlderChats.mockResolvedValueOnce({ ...sample, today: [], older: [row("o2"), row("o1")], next_cursor: null });
    await fetchOlderChats("token");
    expect(listOlderChats).toHaveBeenCalledWith("token", "after-o1");
    const list = getCachedChatList();
    expect(list?.older.map((chat) => chat.id)).toEqual(["o1", "o2"]);
    expect(list?.next_cursor).toBeNull();
  });

  const page = (from: number) => Array.from({ length: 200 }, (_, i) => row(`c${from + i}`));
  /** The first page and five older ones: 1,200 dated chats, the last page read to the end. */
  async function readTo1200(): Promise<void> {
    (api.listChats as jest.Mock).mockResolvedValue({ ...sample, today: page(0), archived: [row("a1")], next_cursor: "p200" });
    await fetchChatList("token");
    for (const from of [200, 400, 600, 800, 1000]) {
      listOlderChats.mockResolvedValueOnce({ ...sample, today: [], older: page(from), next_cursor: from === 1000 ? null : `p${from + 200}` });
      await fetchOlderChats("token");
    }
    expect(getCachedChatList()?.older).toHaveLength(1000);
  }

  it("past the bound, a re-read with the drawer open keeps every row, the end and the archived", async () => {
    await readTo1200();
    await fetchChatList("token", { force: true });
    const kept = getCachedChatList();
    expect(kept?.older).toHaveLength(1000);
    expect(kept?.next_cursor).toBeNull();
    expect(kept?.archived.map((chat) => chat.id)).toEqual(["a1"]);
    expect(chatListPageStartsForTest()).toEqual(["c200", "c400", "c600", "c800", "c1000"]);
    (api.listChats as jest.Mock).mockReset();
  });

  it("a list read for the last account edits nothing of the next one's pages", async () => {
    let finish!: (value: ChatList) => void;
    (api.listChats as jest.Mock).mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const lastAccount = fetchChatList("token", { force: true, trimPages: () => ({ keepThrough: null }) });
    mockSession++;
    await readTo1200();
    finish({ ...sample, today: page(0), next_cursor: "p200" });
    expect((await lastAccount).data).toBeNull();
    expect(chatListPageStartsForTest()).toEqual(["c200", "c400", "c600", "c800", "c1000"]);
    await fetchChatList("token", { force: true, trimPages: () => ({ keepThrough: null }) });
    expect(getCachedChatList()?.next_cursor).toBe("p1000");
    (api.listChats as jest.Mock).mockReset();
  });

  it("past the bound, a re-read with the drawer closed drops the oldest pages read and scrolling reads them again", async () => {
    await readTo1200();
    await fetchChatList("token", { force: true, trimPages: () => ({ keepThrough: null }) });
    const kept = getCachedChatList();
    expect(kept?.today).toHaveLength(200);
    expect(kept?.older.map((chat) => chat.id)).toEqual([200, 400, 600, 800].flatMap((from) => page(from).map((chat) => chat.id)));
    expect(kept?.next_cursor).toBe("p1000");
    expect(chatListPageStartsForTest()).toEqual(["c200", "c400", "c600", "c800"]);

    listOlderChats.mockResolvedValueOnce({ ...sample, today: [], older: page(1000), next_cursor: null });
    await fetchOlderChats("token");
    expect(listOlderChats).toHaveBeenLastCalledWith("token", "p1000");
    expect(getCachedChatList()?.older).toHaveLength(1000);
    expect(chatListPageStartsForTest()).toEqual(["c200", "c400", "c600", "c800", "c1000"]);
    (api.listChats as jest.Mock).mockReset();
  });

  // Review of #3170: the drawer closed at c1040 to c1050, then c1050 written in on another
  // device; the re-read brings it to the top, and the rows read above it must stay.
  it("past the bound, keeps every page when the last row on screen has moved up since", async () => {
    await readTo1200();
    const top = [row("c1050"), ...page(0).slice(0, 199)];
    (api.listChats as jest.Mock).mockResolvedValue({ ...sample, today: top, archived: [row("a1")], next_cursor: "p200" });
    await fetchChatList("token", { force: true, trimPages: () => ({ keepThrough: "c1050" }) });
    const ids = allChatsFromGroups(getCachedChatList()!).map((chat) => chat.id);
    expect(ids).toEqual(expect.arrayContaining(["c1040", "c1049", "c1199"]));
    expect(getCachedChatList()?.next_cursor).toBeNull();
    (api.listChats as jest.Mock).mockReset();
  });

  it("reads nothing once the list holds every chat", async () => {
    seedChatListCacheForTest(sample);
    expect(await fetchOlderChats("token")).toBeNull();
    expect(listOlderChats).not.toHaveBeenCalled();
  });

  it("drops a page a refresh overtook, and another account's page", async () => {
    seedChatListCacheForTest({ ...sample, next_cursor: "after-a" });
    let finish!: (value: ChatList) => void;
    listOlderChats.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const reading = fetchOlderChats("token");
    seedChatListCacheForTest({ ...sample, next_cursor: "after-b" });
    finish({ ...sample, today: [], older: [row("stale")], next_cursor: null });
    await reading;
    expect(getCachedChatList()?.older).toEqual([]);

    seedChatListCacheForTest({ ...sample, next_cursor: "after-b" });
    listOlderChats.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const late = fetchOlderChats("token");
    mockSession++;
    finish({ ...sample, today: [], older: [row("account-a")], next_cursor: null });
    expect(await late).toBeNull();
    expect(getCachedChatList()?.older ?? []).toEqual([]);

  });

  it.each([true, false])("reads a page again when the list was dropped under it (read again already: %s)", async (read) => {
    seedChatListCacheForTest({ ...sample, next_cursor: "after-b" });
    let finish!: (value: ChatList) => void;
    listOlderChats.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const reading = fetchOlderChats("token");
    void invalidateChatListCache(); // an archived chat restored, further down
    const again = { ...sample, next_cursor: "after-b" };
    if (read) seedChatListCacheForTest(again);
    else (api.listChats as jest.Mock).mockResolvedValueOnce(again);
    listOlderChats.mockResolvedValueOnce({ ...sample, today: [], older: [row("restored"), row("z")], next_cursor: null });
    finish({ ...sample, today: [], older: [row("z")], next_cursor: null });
    await reading;
    expect(getCachedChatList()?.older.map((chat) => chat.id).sort()).toEqual(["restored", "z"]);
    expect(getCachedChatList()?.next_cursor).toBeNull();
  });

  it("keeps a chat deleted while its page was read out of it", async () => {
    const old = row("old"); // restored from the archive, over the newest page
    seedChatListCacheForTest({ ...sample, older: [old], next_cursor: "after-b" });
    let finish!: (value: ChatList) => void;
    listOlderChats.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const reading = fetchOlderChats("token");
    updateChatListCache((list) => removeChatFromGroups(list, "old"));
    finish({ ...sample, today: [], older: [old, row("z")], next_cursor: null });
    await reading;
    expect(getCachedChatList()?.older.map((chat) => chat.id)).toEqual(["z"]);
  });

  it.each([
    ["not listed", {}],
    ["archived", { archived: [row("p")] }],
    ["pinned, and unpinned as the page was read", { pinned: [row("p")] }],
  ])("keeps a chat pinned by a refresh while its page was read in Pinned (%s before)", async (_was, before) => {
    seedChatListCacheForTest({ ...sample, ...before, next_cursor: "after-b" });
    let finish!: (value: ChatList) => void;
    listOlderChats.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const reading = fetchOlderChats("token");
    const now = jest.spyOn(Date, "now").mockReturnValue(Date.now() + 1000); // a later read
    seedChatListCacheForTest({ ...sample, pinned: [row("p")], next_cursor: "after-b" });
    now.mockRestore();
    finish({ ...sample, today: [], older: [row("p"), row("z")], next_cursor: null });
    await reading;
    expect(getCachedChatList()?.pinned.map((chat) => chat.id)).toEqual(["p"]);
    expect(getCachedChatList()?.older.map((chat) => chat.id)).toEqual(["z"]);
  });

  it("takes a chat unpinned elsewhere out of Pinned though it was renamed here meanwhile", async () => {
    seedChatListCacheForTest({ ...sample, pinned: [row("p")], next_cursor: "after-b" });
    let finish!: (value: ChatList) => void;
    listOlderChats.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const reading = fetchOlderChats("token");
    updateChatListCache((list) => ({ ...list, pinned: list.pinned.map((chat) => ({ ...chat, title: "Renamed" })) }));
    finish({ ...sample, today: [], older: [row("p")], next_cursor: null });
    await reading;
    expect(getCachedChatList()?.pinned).toEqual([]);
    expect(getCachedChatList()?.older.map((chat) => chat.id)).toEqual(["p"]);
  });

  it("brings back no new chat the page never held", async () => {
    seedChatListCacheForTest({ ...sample, next_cursor: "after-b" });
    let finish!: (value: ChatList) => void;
    listOlderChats.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const reading = fetchOlderChats("token");
    updateChatListCache((list) => insertChatIntoGroups(list, row("new")));
    seedChatListCacheForTest({ ...sample, next_cursor: "after-b" }); // deleted elsewhere: the list read again lacks it
    finish({ ...sample, today: [], older: [row("z")], next_cursor: null });
    await reading;
    expect(allChatsFromGroups(getCachedChatList()!).map((chat) => chat.id)).not.toContain("new");
  });
});

describe("archived chats past the first page", () => {
  const row = (id: string) => ({ ...sample.today[0]!, id, title: id, updated_at: dated(id), archived: true });
  const listArchivedChats = api.listArchivedChats as jest.Mock;
  beforeEach(() => { jest.clearAllMocks(); mockSession = 0; invalidateChatListCache(); });

  it("reads the page after the archived cursor and appends it", async () => {
    seedChatListCacheForTest({ ...sample, archived: [row("a1")], archived_next_cursor: "after-a1" });
    listArchivedChats.mockResolvedValueOnce({ items: [row("a2")], next_cursor: null });
    await fetchMoreArchivedChats("token");
    expect(listArchivedChats).toHaveBeenCalledWith("token", "after-a1");
    expect(getCachedChatList()?.archived.map((chat) => chat.id)).toEqual(["a1", "a2"]);
    expect(getCachedChatList()?.archived_next_cursor).toBeNull();
  });

  it("drops a page when an unarchive or delete dropped the list under it", async () => {
    const first = { ...sample, archived: [{ ...sample.today[0], id: "a1", archived: true }], archived_next_cursor: "after-a1" };
    seedChatListCacheForTest(first);
    let land!: (page: object) => void;
    listArchivedChats.mockReturnValueOnce(new Promise((resolve) => { land = resolve; }));
    const reading = fetchMoreArchivedChats("token");
    await invalidateChatListCache();
    seedChatListCacheForTest(first); // read again, ending on the same cursor
    land({ items: [{ ...first.archived[0], id: "gone" }], next_cursor: null });
    expect(await reading).toBeNull();
    expect(getCachedChatList()?.archived.map((chat) => chat.id)).toEqual(["a1"]);
  });

  // An old chat archived over the newest page is on screen before its own page is read.
  it.each(["deleted", "restored"])("keeps a chat %s while its page was read out of it", async (change) => {
    const old = row("old");
    seedChatListCacheForTest({ ...sample, archived: [row("a1"), old], archived_next_cursor: "after-a1" });
    let land!: (page: object) => void;
    listArchivedChats.mockReturnValueOnce(new Promise((resolve) => { land = resolve; }));
    const reading = fetchMoreArchivedChats("token");
    updateChatListCache((list) => change === "deleted"
      ? removeChatFromGroups(list, "old")
      : patchChatListGroupsMany(list, [["old", { archived: false }]]));
    land({ items: [old, row("a2")], next_cursor: null });
    await reading;
    const list = getCachedChatList()!;
    expect(list.archived.map((chat) => chat.id).sort()).toEqual(["a1", "a2"]);
    expect(allChatsFromGroups(list).filter((chat) => chat.id === "old")).toHaveLength(change === "deleted" ? 0 : 1);
  });

  it("keeps a chat restored elsewhere that a refresh brought while its page was read", async () => {
    seedChatListCacheForTest({ ...sample, archived: [row("a1")], archived_next_cursor: "after-a1" });
    let land!: (page: object) => void;
    listArchivedChats.mockReturnValueOnce(new Promise((resolve) => { land = resolve; }));
    const reading = fetchMoreArchivedChats("token");
    const back = { ...row("back"), archived: false, pinned: true };
    seedChatListCacheForTest({ ...sample, pinned: [back], archived: [row("a1")], archived_next_cursor: "after-a1" });
    land({ items: [row("back"), row("a2")], next_cursor: null });
    await reading;
    expect(getCachedChatList()?.pinned.map((chat) => chat.id)).toEqual(["back"]);
    expect(getCachedChatList()?.archived.map((chat) => chat.id)).toEqual(["a1", "a2"]);
  });

  // The delete's last step falls in any of the steps the landing page takes to reach the list.
  it.each([0, 1, 2, 3, 4, 5])("takes out a chat whose delete ends as its page lands (step %i)", async (at) => {
    const old = row("old");
    seedChatListCacheForTest({ ...sample, archived: [row("a1")], archived_next_cursor: "after-a1" });
    let land!: (page: object) => void;
    const answer = new Promise<object>((resolve) => { land = resolve; });
    listArchivedChats.mockReturnValueOnce(answer);
    const reading = fetchMoreArchivedChats("token");
    const deleting = (async () => {
      await answer;
      for (let step = 0; step < at; step += 1) await Promise.resolve();
      updateChatListCache((list) => removeChatFromGroups(list, "old"));
    })();
    land({ items: [old, row("a2")], next_cursor: null });
    await Promise.all([reading, deleting]);
    expect(getCachedChatList()?.archived.map((chat) => chat.id)).toEqual(["a1", "a2"]);
  });

  it("keeps a row's newer title over an edit older than it", async () => {
    seedChatListCacheForTest({ ...sample, archived: [row("a1")], archived_next_cursor: "after-a1" });
    let land!: (page: object) => void;
    listArchivedChats.mockReturnValueOnce(new Promise((resolve) => { land = resolve; }));
    const reading = fetchMoreArchivedChats("token");
    updateChatListCache((list) => patchChatListGroupsMany(list, [["a1", { title: "Mine" }]]));
    // Renamed on another device since, and read again with the same cursor.
    seedChatListCacheForTest({ ...sample, archived: [{ ...row("a1"), title: "Newer" }], archived_next_cursor: "after-a1" });
    land({ items: [row("a2")], next_cursor: null });
    await reading;
    expect(getCachedChatList()?.archived.map((chat) => chat.title)).toEqual(["Newer", "a2"]);
  });

  it("reads nothing once every archived chat is listed", async () => {
    seedChatListCacheForTest(sample);
    expect(await fetchMoreArchivedChats("token")).toBeNull();
    expect(listArchivedChats).not.toHaveBeenCalled();
  });
});
