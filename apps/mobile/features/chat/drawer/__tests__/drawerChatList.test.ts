import {
  drawerChatFetchMode,
  drawerPageTrim,
  insertChatIntoGroups,
  shouldWarmClosedDrawerChatList,
} from "@/features/chat/drawer/drawerChatList";
import {
  chatRecencySection,
  insertNewChatsByRecency,
  patchChatListGroupsMany,
  regroupChatsByRecency,
  removeChatFromGroups,
  removeChatsFromGroups,
  type ChatListSectionKey,
} from "@/features/chat/model/listSections";
import { drawerListView, type DrawerChatListItem } from "@/features/chat/drawer/drawerListItems";
import type { Chat, ChatList } from "@/lib/api";

const empty: ChatList = {
  pinned: [],
  today: [],
  yesterday: [],
  last_7_days: [],
  this_month: [],
  older: [],
  archived: [],
};

function chat(id: string, overrides: Partial<Chat> = {}): Chat {
  return {
    id,
    title: null,
    model: "free-chat",
    pinned: false,
    created_at: "2026-07-01T12:00:00Z",
    updated_at: "2026-07-01T12:00:00Z",
    ...overrides,
  };
}

beforeEach(() => { jest.useFakeTimers().setSystemTime(new Date(2026, 6, 1, 14)); });
afterEach(() => { jest.useRealTimers(); });

describe("drawerChatFetchMode", () => {
  const base = {
    isDrawerOpen: true,
    hasToken: true,
    hasLoadedOnce: false,
  };

  it("skips spinner path while the drawer is closed (idle warm is separate)", () => {
    expect(drawerChatFetchMode({ ...base, isDrawerOpen: false })).toBe("skip");
  });

  it("full-fetches on first open", () => {
    expect(drawerChatFetchMode(base)).toBe("full");
  });

  it("reads a painted list again behind its rows (useDrawerChatList skips a fresh one)", () => {
    expect(drawerChatFetchMode({ ...base, hasLoadedOnce: true })).toBe("revalidate");
  });

  it("does not idle-warm GET /chats after the drawer already listed chats", () => {
    expect(
      shouldWarmClosedDrawerChatList({
        hasToken: true,
        isDrawerOpen: false,
        hasLoadedOnce: true,
      }),
    ).toBe(false);
    expect(
      shouldWarmClosedDrawerChatList({
        hasToken: true,
        isDrawerOpen: false,
        hasLoadedOnce: false,
      }),
    ).toBe(true);
    expect(
      shouldWarmClosedDrawerChatList({
        hasToken: true,
        isDrawerOpen: true,
        hasLoadedOnce: false,
      }),
    ).toBe(false);
  });

});

describe("insertChatIntoGroups", () => {
  it("adds a new chat to today", () => {
    const next = insertChatIntoGroups(empty, chat("a"));
    expect(next.today.map((c) => c.id)).toEqual(["a"]);
  });

  it("does not duplicate an existing chat", () => {
    const groups: ChatList = { ...empty, today: [chat("a")] };
    const next = insertChatIntoGroups(groups, chat("a", { title: "Renamed" }));
    expect(next).toBe(groups);
    expect(next.today).toHaveLength(1);
  });

  it("adds pinned chats to pinned", () => {
    const next = insertChatIntoGroups(empty, chat("p", { pinned: true }));
    expect(next.pinned.map((c) => c.id)).toEqual(["p"]);
    expect(next.today).toHaveLength(0);
  });

  it("adds archived chats to archived", () => {
    const next = insertChatIntoGroups(empty, chat("z", { archived: true }));
    expect(next.archived.map((c) => c.id)).toEqual(["z"]);
  });
});

describe("archive/unarchive move (remove + reinsert with flipped field)", () => {
  it("moves an active chat into archived", () => {
    const groups: ChatList = { ...empty, today: [chat("a")] };
    const removed = removeChatFromGroups(groups, "a");
    const next = insertChatIntoGroups(removed, { ...chat("a"), archived: true });
    expect(next.today).toHaveLength(0);
    expect(next.archived.map((c) => c.id)).toEqual(["a"]);
  });

  it("moves an archived chat back to today when unarchived", () => {
    const groups: ChatList = { ...empty, archived: [chat("a", { archived: true })] };
    const removed = removeChatFromGroups(groups, "a");
    const next = insertChatIntoGroups(removed, { ...chat("a"), archived: false });
    expect(next.archived).toHaveLength(0);
    expect(next.today.map((c) => c.id)).toEqual(["a"]);
  });

  it("moves an archived pinned chat back to pinned when unarchived", () => {
    const groups: ChatList = {
      ...empty,
      archived: [chat("a", { archived: true, pinned: true })],
    };
    const removed = removeChatFromGroups(groups, "a");
    const next = insertChatIntoGroups(removed, { ...chat("a"), archived: false, pinned: true });
    expect(next.archived).toHaveLength(0);
    expect(next.pinned.map((c) => c.id)).toEqual(["a"]);
  });
});


it("moves a header pin patch into Pinned and restores the activity bucket on unpin", () => {
  const old = chat("old", { updated_at: new Date(2026, 5, 1).toISOString() });
  const groups = { ...empty, older: [old] };
  const pinned = patchChatListGroupsMany(groups, [[old.id, { pinned: true }]]);
  expect(pinned.older).toEqual([]);
  expect(pinned.pinned[0].id).toBe(old.id);
  const restored = patchChatListGroupsMany(pinned, [[old.id, { pinned: false }]]);
  expect(restored.today).toEqual([]);
  expect(restored.older[0].id).toBe(old.id);
});

it("archive clears pinned and rollback restores the original pinned row", () => {
  const old = chat("pinned", { pinned: true });
  const archived = patchChatListGroupsMany({ ...empty, pinned: [old] }, [[old.id, { archived: true }]]);
  expect(archived.pinned).toEqual([]);
  expect(archived.archived[0]).toMatchObject({ archived: true, pinned: false });
  const rollback = patchChatListGroupsMany(archived, [[old.id, { archived: false, pinned: true }]]);
  expect(rollback.archived).toEqual([]);
  expect(rollback.pinned[0].id).toBe(old.id);
});

it("restores deleted old chats to their date bucket in newest-first order", () => {
  const first = chat("newer", { updated_at: new Date(2026, 5, 10).toISOString() });
  const restored = insertChatIntoGroups({ ...empty, older: [first] }, chat("old", { updated_at: new Date(2026, 5, 1).toISOString() }));
  expect(restored.today).toEqual([]);
  expect(restored.older.map((row) => row.id)).toEqual(["newer", "old"]);
});

it.each([
  [new Date(2026, 6, 1, 0), "today"],
  [new Date(2026, 5, 30, 23), "yesterday"],
  [new Date(2026, 5, 24, 0), "last_7_days"],
  [new Date(2026, 5, 23, 23), "older"],
])("uses calendar-day boundaries across the start of a month", (updated, section) => {
  expect(chatRecencySection(chat("day", { updated_at: updated.toISOString() }))).toBe(section);
});

describe("regroupChatsByRecency", () => {
  // Local `Date` fields: each case holds in whatever zone the tests run in.
  const at = (...parts: [number, number, number, number, number?]) => new Date(...parts).toISOString();
  const ids = (rows: Chat[]) => rows.map((row) => row.id);

  it("moves a list kept from yesterday to today's headings, leaving pinned and archived as they are", () => {
    const pinned = [chat("pinned", { pinned: true })];
    const archived = [chat("archived", { archived: true })];
    const kept: ChatList = {
      ...empty,
      pinned,
      archived,
      today: [chat("yesterday-morning", { updated_at: at(2026, 5, 30, 9) })],
      yesterday: [chat("two-days-ago", { updated_at: at(2026, 5, 29, 20) })],
    };
    const now = regroupChatsByRecency(kept);
    expect(now.today).toEqual([]);
    expect(ids(now.yesterday)).toEqual(["yesterday-morning"]);
    expect(ids(now.last_7_days)).toEqual(["two-days-ago"]);
    expect(now.pinned).toBe(pinned);
    expect(now.archived).toBe(archived);
  });

  it("files a chat from just after local midnight under Today, where a UTC grouping said Yesterday", () => {
    const kept: ChatList = { ...empty, yesterday: [chat("after-midnight", { updated_at: at(2026, 6, 1, 0, 5) })] };
    expect(ids(regroupChatsByRecency(kept).today)).toEqual(["after-midnight"]);
  });

  it("hands back the same list when no chat moves", () => {
    const fresh: ChatList = {
      ...empty,
      today: [chat("now", { updated_at: at(2026, 6, 1, 13) })],
      older: [chat("old", { updated_at: at(2026, 4, 1, 9) })],
    };
    expect(regroupChatsByRecency(fresh)).toBe(fresh);
  });

  it("keeps newest first where chats filed on different days meet", () => {
    // 08:00 yesterday sat under a stale Today; 09:00 yesterday was filed under Yesterday today.
    const mixed: ChatList = {
      ...empty,
      today: [chat("eight", { updated_at: at(2026, 5, 30, 8) })],
      yesterday: [chat("nine", { updated_at: at(2026, 5, 30, 9) })],
    };
    expect(ids(regroupChatsByRecency(mixed).yesterday)).toEqual(["nine", "eight"]);
  });
});

/**
 * The one-at-a-time edits as they were before the batched ones (main before audit MX-5), kept
 * here as the reference: today's single edits call the batched code, so comparing with them
 * would compare it with itself.
 */
const SECTIONS = ["pinned", "today", "yesterday", "last_7_days", "this_month", "older", "archived"] as const;
const referenceNewestFirst = (a: Chat, b: Chat) =>
  Date.parse(b.updated_at) - Date.parse(a.updated_at) || b.id.localeCompare(a.id);
function referenceRemove(groups: ChatList, chatId: string): ChatList {
  const next = { ...groups };
  for (const key of SECTIONS) next[key] = groups[key].filter((row) => row.id !== chatId);
  return next;
}
function referenceInsert(groups: ChatList, row: Chat): ChatList {
  const key = row.archived ? "archived" : row.pinned ? "pinned" : chatRecencySection(row);
  return { ...groups, [key]: [...groups[key], row].sort(referenceNewestFirst) };
}
function referenceInsertIfNew(groups: ChatList, row: Chat): ChatList {
  return SECTIONS.some((key) => groups[key].some((listed) => listed.id === row.id)) ? groups : referenceInsert(groups, row);
}
function referencePatch(groups: ChatList, chatId: string, patch: Partial<Chat>): ChatList {
  const found = SECTIONS.flatMap((key) => groups[key]).find((row) => row.id === chatId);
  if (!found) return groups;
  const updated = { ...found, ...patch };
  if (patch.archived === true) updated.pinned = false;
  if (updated.pinned !== found.pinned || updated.archived !== found.archived || updated.updated_at !== found.updated_at) {
    return referenceInsert(referenceRemove(groups, chatId), updated);
  }
  const next = { ...groups };
  for (const key of SECTIONS) next[key] = groups[key].map((row) => (row.id === chatId ? updated : row));
  return next;
}

describe("editing many chats at once (audit MX-5)", () => {
  // A list of 60 chats over every section, some out of order as a page from disk may be.
  const day = (n: number) => `2026-0${1 + (n % 6)}-${String(1 + (n % 27)).padStart(2, "0")}T${String(n % 24).padStart(2, "0")}:00:00Z`;
  const rows = Array.from({ length: 60 }, (_, i) =>
    chat(`c${i}`, { updated_at: day(i), pinned: i % 7 === 0, archived: i % 11 === 0 ? true : undefined }));
  const list: ChatList = {
    ...empty,
    pinned: rows.filter((r) => r.pinned && !r.archived),
    today: rows.slice(0, 5).filter((r) => !r.pinned && !r.archived),
    older: rows.slice(5).filter((r) => !r.pinned && !r.archived).reverse(),
    archived: rows.filter((r) => r.archived),
  };

  it("archives as archiving them one by one does, pins cleared", () => {
    const patches = rows.filter((_, i) => i % 3 === 0).map((r) => [r.id, { archived: true, pinned: false }] as const);
    const oneByOne = patches.reduce((groups, [id, patch]) => referencePatch(groups, id, patch), list);
    expect(patchChatListGroupsMany(list, patches)).toEqual(oneByOne);
  });

  it("restores rows and edits in place as patching them one by one does", () => {
    const patches = [
      ...rows.slice(0, 20).map((r) => [r.id, { ...r, title: `T ${r.id}` }] as const),
      ["missing", { archived: true }] as const,
      ...rows.slice(20, 30).map((r) => [r.id, { pinned: !r.pinned, updated_at: "2026-07-01T09:00:00Z" }] as const),
    ];
    const oneByOne = patches.reduce((groups, [id, patch]) => referencePatch(groups, id, patch), list);
    expect(patchChatListGroupsMany(list, patches)).toEqual(oneByOne);
  });

  it("edits a chat named twice as editing it twice does", () => {
    const id = rows[3]!.id;
    const twice = [[id, { archived: true }], [id, { archived: true }]] as const;
    const oneByOne = twice.reduce((groups, [chatId, patch]) => referencePatch(groups, chatId, patch), list);
    expect(patchChatListGroupsMany(list, twice)).toEqual(oneByOne);
    expect(patchChatListGroupsMany(list, twice).archived.filter((row) => row.id === id)).toHaveLength(1);
    const removed = removeChatsFromGroups(list, new Set([id]));
    expect(insertNewChatsByRecency(removed, [rows[3]!, { ...rows[3]!, title: "Second" }])).toEqual(
      referenceInsertIfNew(removed, rows[3]!),
    );
  });

  it("keeps the single edits on the same rule", () => {
    const id = rows[4]!.id;
    expect(patchChatListGroupsMany(list, [[id, { archived: true }]])).toEqual(referencePatch(list, id, { archived: true }));
    expect(removeChatFromGroups(list, id)).toEqual(referenceRemove(list, id));
  });

  it("removes and inserts as doing it one by one does", () => {
    const ids = rows.filter((_, i) => i % 4 === 1).map((r) => r.id);
    const removedOneByOne = ids.reduce((groups, id) => referenceRemove(groups, id), list);
    const removed = removeChatsFromGroups(list, new Set(ids));
    expect(removed).toEqual(removedOneByOne);
    const back = rows.filter((_, i) => i % 4 === 1 || i === 2);
    expect(insertNewChatsByRecency(removed, back)).toEqual(
      back.reduce((groups, row) => referenceInsertIfNew(groups, row), removed),
    );
  });
});

// Review of #3168: a re-read's cut never moves the rows the drawer's list shows.
describe("the drawer's view and the cut it allows", () => {
  const at = (id: string, section: ChatListSectionKey): DrawerChatListItem =>
    ({ type: "row", key: id, section, chat: { id } as Chat });

  it("drawerListView names the last dated chat on screen and whether the end is", () => {
    expect(drawerListView([])).toEqual({ lastDated: null, atEnd: false });
    expect(drawerListView([at("p", "pinned"), at("a", "today"), at("b", "older")])).toEqual({ lastDated: "b", atEnd: false });
    expect(drawerListView([at("p", "pinned")])).toEqual({ lastDated: null, atEnd: false });
    expect(drawerListView([at("b", "older"), { type: "olderMore", key: "older-more", cursor: "c" }])).toEqual({ lastDated: "b", atEnd: true });
    expect(drawerListView([at("b", "older"), at("x", "archived")]).atEnd).toBe(true);
    expect(drawerListView([{ type: "archivedMore", key: "archived-more" }]).atEnd).toBe(true);
  });

  it("drawerPageTrim cuts only closed and away from the end, below the rows on screen", () => {
    expect(drawerPageTrim(true, { lastDated: null, atEnd: false })).toBeNull();
    expect(drawerPageTrim(false, { lastDated: "b", atEnd: true })).toBeNull();
    expect(drawerPageTrim(false, { lastDated: "b", atEnd: false })).toEqual({ keepThrough: "b" });
    expect(drawerPageTrim(false, { lastDated: null, atEnd: false })).toEqual({ keepThrough: null });
  });
});
