import {
  activeChatsFromGroups,
  appendArchivedChats,
  appendOlderChats,
  capLoadedPages,
  emptyChatList,
  FIRST_PAGE_ARCHIVED_CHATS,
  FIRST_PAGE_DATED_CHATS,
  firstPageOf,
  keepLoadedPages,
  LOADED_DATED_CHATS_MAX,
  removeChatFromGroups,
  sameChatRows,
} from "@/features/chat/model/listSections";

describe("chatListSections", () => {
  it("emptyChatList has all buckets", () => {
    expect(emptyChatList()).toEqual({
      pinned: [],
      today: [],
      yesterday: [],
      last_7_days: [],
      this_month: [],
      older: [],
      archived: [],
    });
  });

  it("activeChatsFromGroups excludes archived", () => {
    const groups = emptyChatList();
    groups.archived.push({
      id: "a",
      title: null,
      model: "free-chat",
      pinned: false,
      archived: true,
      created_at: "",
      updated_at: "",
    });
    groups.today.push({
      id: "t",
      title: null,
      model: "free-chat",
      pinned: false,
      created_at: "",
      updated_at: "",
    });
    expect(activeChatsFromGroups(groups).map((c) => c.id)).toEqual(["t"]);
  });
});


describe("older chat pages (CLAR-12)", () => {
  const chat = (id: string, day = 1) => {
    const at = `2026-01-${String(day).padStart(2, "0")}T00:00:00Z`;
    return { id, title: id, model: "free-chat", pinned: false, created_at: at, updated_at: at };
  };

  it("appends each dated group below what is shown, once, and takes the page's cursor", () => {
    const shown = { ...emptyChatList(), pinned: [chat("p")], older: [chat("a", 9)], next_cursor: "after-a" };
    const page = { ...emptyChatList(), older: [chat("a", 9), chat("b", 8)], next_cursor: "after-b" };
    const merged = appendOlderChats(shown, page);
    expect(merged.older.map((row) => row.id)).toEqual(["a", "b"]);
    expect(merged.pinned.map((row) => row.id)).toEqual(["p"]);
    expect(merged.next_cursor).toBe("after-b");
  });

  it("keeps the cursor when a chat leaves the list", () => {
    const groups = { ...emptyChatList(), older: [chat("a")], next_cursor: "after-a" };
    expect(removeChatFromGroups(groups, "a").next_cursor).toBe("after-a");
  });

  it("appends a page of archived chats below the ones shown, with the next cursor", () => {
    const shown = { ...emptyChatList(), archived: [chat("a", 9)], archived_next_cursor: "after-a" };
    const merged = appendArchivedChats(shown, { ...emptyChatList(), archived: [chat("a", 9), chat("b", 8)] });
    expect(merged.archived.map((row) => row.id)).toEqual(["a", "b"]);
    expect(merged.archived_next_cursor).toBeNull();
  });

  it("moves a chat archived on another device out of its date when its archived page comes", () => {
    const shown = { ...emptyChatList(), older: [chat("elsewhere", 5), chat("kept", 4)], archived: [chat("a", 9)] };
    const merged = appendArchivedChats(shown, { ...emptyChatList(), archived: [chat("elsewhere", 5)] });
    expect(merged.archived.map((row) => row.id)).toEqual(["a", "elsewhere"]);
    expect(merged.older.map((row) => row.id)).toEqual(["kept"]);
  });

  it("moves one filed under another date meanwhile: a new day is no change to the chat", () => {
    const elsewhere = chat("elsewhere", 5);
    const asked = { ...emptyChatList(), this_month: [elsewhere] };
    const shown = { ...emptyChatList(), older: [elsewhere] };
    const merged = appendArchivedChats(shown, { ...emptyChatList(), archived: [chat("elsewhere", 5)] }, asked);
    expect(merged.archived.map((row) => row.id)).toEqual(["elsewhere"]);
    expect(merged.older).toEqual([]);
  });

  // Restoring or pinning a chat moves no time: only when it came there says which is newer.
  it.each(["pinned", "older"] as const)("keeps a chat restored to %s while its archived page was on its way", (key) => {
    const asked = { ...emptyChatList(), archived: [chat("a", 9)] };
    const shown = { ...asked, [key]: [chat("back", 5)] };
    const merged = appendArchivedChats(shown, { ...emptyChatList(), archived: [chat("back", 5), chat("b", 4)] }, asked);
    expect(merged[key].map((row) => row.id)).toEqual(["back"]);
    expect(merged.archived.map((row) => row.id)).toEqual(["a", "b"]);
  });

  it("takes a chat restored on another device out of the archive when its dated page comes", () => {
    const shown = { ...emptyChatList(), older: [chat("a", 9)], archived: [chat("back", 5), chat("kept", 4)] };
    const merged = appendOlderChats(shown, { ...emptyChatList(), older: [chat("back", 5)] });
    expect(merged.older.map((row) => row.id)).toEqual(["a", "back"]);
    expect(merged.archived.map((row) => row.id)).toEqual(["kept"]);
  });

  it.each(["pinned", "archived"] as const)("keeps a chat %s while its dated page was on its way", (key) => {
    const asked = { ...emptyChatList(), older: [chat("a", 9)] };
    const shown = { ...asked, [key]: [chat("moved", 5)] };
    const merged = appendOlderChats(shown, { ...emptyChatList(), older: [chat("moved", 5), chat("b", 4)] }, asked);
    expect(merged[key].map((row) => row.id)).toEqual(["moved"]);
    expect(merged.older.map((row) => row.id)).toEqual(["a", "b"]);
  });

  it("puts a page above an older chat moved into the list before it was read", () => {
    // Unpinned (or archived) while only the newest page was loaded.
    const early = { ...emptyChatList(), older: [chat("newest", 20), chat("moved", 2)], next_cursor: "after-newest" };
    const page = { ...emptyChatList(), older: [chat("middle", 10), chat("moved", 2), chat("last", 1)] };
    expect(appendOlderChats(early, page).older.map((row) => row.id)).toEqual(["newest", "middle", "moved", "last"]);
    const archive = { ...emptyChatList(), archived: [chat("newest", 20), chat("moved", 2)] };
    const more = appendArchivedChats(archive, { ...emptyChatList(), archived: [chat("middle", 10), chat("last", 1)] });
    expect(more.archived.map((row) => row.id)).toEqual(["newest", "middle", "moved", "last"]);
  });

  it("orders chats of one moment as the server does, by id", () => {
    const early = { ...emptyChatList(), older: [chat("a", 5)] };
    const page = { ...emptyChatList(), older: [chat("z", 5), chat("y", 5)] };
    expect(appendOlderChats(early, page).older.map((row) => row.id)).toEqual(["z", "y", "a"]);
  });

  it("orders chats a few microseconds apart as the server does", () => {
    const at = (id: string, micros: string) => ({ ...chat(id), updated_at: `2026-12-25T00:00:00.123${micros}Z` });
    const early = { ...emptyChatList(), older: [at("a", "999")] };
    const page = { ...emptyChatList(), older: [at("z", "001")] };
    expect(appendOlderChats(early, page).older.map((row) => row.id)).toEqual(["a", "z"]);
  });
});

describe("keepLoadedPages", () => {
  const row = (id: string, updated = "2026-01-01T00:00:00Z") =>
    ({ id, title: id, model: "free-chat", pinned: false, created_at: updated, updated_at: updated });
  const page1 = { ...emptyChatList(), today: [row("new")], older: [row("b"), row("c")], next_cursor: "after-c" };
  // The drawer read the first page, then one page of older chats and one of archived chats.
  const shown = {
    ...page1,
    older: [row("b"), row("c"), row("d"), row("e")],
    next_cursor: null,
    archived: [row("a1"), row("a2"), row("a3")],
    archived_next_cursor: "after-a3",
  };

  it("keeps the older and archived pages read below a first page that still leads into them", () => {
    const fresh = {
      ...page1, today: [row("newest", "2026-01-02T00:00:00Z"), row("new")],
      archived: [row("a1"), row("a2")], archived_next_cursor: "after-a2",
    };
    const merged = keepLoadedPages(shown, fresh);
    expect(merged.today.map((chat) => chat.id)).toEqual(["newest", "new"]);
    expect(merged.older.map((chat) => chat.id)).toEqual(["b", "c", "d", "e"]);
    expect(merged.next_cursor).toBeNull();
    expect(merged.archived.map((chat) => chat.id)).toEqual(["a1", "a2", "a3"]);
    expect(merged.archived_next_cursor).toBe("after-a3");
  });

  it("takes a row the first page holds now from the page, not from below", () => {
    const fresh = { ...page1, today: [row("d", "2026-01-03T00:00:00Z"), row("new")] };
    const merged = keepLoadedPages(shown, fresh);
    expect(merged.today.map((chat) => chat.id)).toEqual(["d", "new"]);
    expect(merged.older.map((chat) => chat.id)).toEqual(["b", "c", "e"]);
  });

  it("is the first page alone when it no longer leads into the rows below, or holds the whole list", () => {
    // More new chats than a page: its last row is not one the list holds, and its cursor reads on.
    const pushed = { ...emptyChatList(), today: [row("n1"), row("n2")], next_cursor: "after-n2" };
    expect(keepLoadedPages(shown, pushed)).toEqual(pushed);
    const whole = { ...emptyChatList(), today: [row("new")], older: [row("b")], next_cursor: null };
    expect(keepLoadedPages(shown, whole)).toEqual(whole);
  });
});

describe("the list's bounds", () => {
  const chat = (id: string) => ({ id, title: id, model: "free-chat", pinned: false, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" });
  const chats = (prefix: string, count: number) => Array.from({ length: count }, (_, i) => chat(`${prefix}${i}`));

  it("firstPageOf keeps the first page's dated and archived chats, in order across sections", () => {
    const list = {
      ...emptyChatList(),
      pinned: chats("p", 3),
      today: chats("t", 150),
      older: chats("o", 100),
      archived: chats("a", 60),
      next_cursor: "after",
      archived_next_cursor: "after-archived",
    };
    const stored = firstPageOf(list);
    expect(stored.pinned).toBe(list.pinned);
    expect(stored.today).toEqual(list.today);
    expect(stored.older.map((c) => c.id)).toEqual(list.older.slice(0, FIRST_PAGE_DATED_CHATS - 150).map((c) => c.id));
    expect(stored.archived).toHaveLength(FIRST_PAGE_ARCHIVED_CHATS);
  });

  it("firstPageOf gives the same list back when it is the first page, cursors kept", () => {
    const list = { ...emptyChatList(), today: chats("t", 200), archived: chats("a", 50), next_cursor: "after" };
    expect(firstPageOf(list)).toBe(list);
    const archivedOnly = { ...emptyChatList(), archived: chats("a", 51), archived_next_cursor: "x" };
    expect(firstPageOf(archivedOnly).archived).toHaveLength(50);
  });

  it("sameChatRows compares rows by object, section by section", () => {
    const list = { ...emptyChatList(), today: chats("t", 2) };
    expect(sameChatRows(list, { ...list, today: [...list.today] })).toBe(true);
    expect(sameChatRows(list, { ...list, today: [list.today[0]!, { ...list.today[1]! }] })).toBe(false);
    expect(sameChatRows(list, { ...list, today: list.today.slice(0, 1) })).toBe(false);
    expect(sameChatRows(list, { ...list, today: [], yesterday: list.today })).toBe(false);
    expect(sameChatRows(list, { ...list, archived: [chat("a")] })).toBe(false);
  });

  it("capLoadedPages cuts at the last page start within the bound and takes its cursor", () => {
    const list = { ...emptyChatList(), today: chats("t", 5), older: chats("o", 10), next_cursor: "end" };
    const starts = new Map([["o0", "at-o0"], ["o5", "at-o5"], ["o9", "at-o9"]]);
    const capped = capLoadedPages(list, starts, 12);
    expect(capped.today).toEqual(list.today);
    expect(capped.older.map((c) => c.id)).toEqual(["o0", "o1", "o2", "o3", "o4"]);
    expect(capped.next_cursor).toBe("at-o5");
    expect(capLoadedPages(list, starts, 10).next_cursor).toBe("at-o5");
    expect(capLoadedPages(list, starts, 9).next_cursor).toBe("at-o0");
  });

  // Review of #3168: the cut never takes a row the drawer's list shows.
  it("capLoadedPages cuts only below the last dated chat on screen", () => {
    const list = { ...emptyChatList(), today: chats("t", 5), older: chats("o", 10), next_cursor: "end" };
    const starts = new Map([["o0", "at-o0"], ["o5", "at-o5"], ["o9", "at-o9"]]);
    expect(capLoadedPages(list, starts, 12, "o2").next_cursor).toBe("at-o5");
    expect(capLoadedPages(list, starts, 12, "o4").next_cursor).toBe("at-o5");
    expect(capLoadedPages(list, starts, 12, "o5")).toBe(list);
    expect(capLoadedPages(list, starts, 9, "t1").next_cursor).toBe("at-o0");
    expect(capLoadedPages(list, starts, 9, "o0")).toBe(list);
  });

  // Review of #3170: the row on screen judged in the list the drawer showed, not the re-read's.
  it("capLoadedPages keeps every page when the row on screen is gone or has moved up", () => {
    const list = { ...emptyChatList(), today: chats("t", 5), older: chats("o", 10), next_cursor: "end" };
    const starts = new Map([["o0", "at-o0"], ["o5", "at-o5"], ["o9", "at-o9"]]);
    // Deleted or pinned since: the rows read above it are no longer found by it.
    expect(capLoadedPages(list, starts, 12, "gone")).toBe(list);
    // Written in on another device: the re-read brings it to the top; the rows the user read
    // above it (o0 to o3) are now below it, and stay.
    const o4 = list.older[4]!;
    const bumped = { ...list, today: [o4, ...list.today], older: list.older.filter((c) => c !== o4) };
    expect(capLoadedPages(bumped, starts, 12, "o4", list)).toBe(bumped);
    // Moved down (new chats above it): cut below where it stands now.
    const pushed = { ...list, today: [chat("n0"), ...list.today] };
    const cut = capLoadedPages(pushed, starts, 12, "o4", list);
    expect(cut.next_cursor).toBe("at-o5");
    expect(cut.older.at(-1)?.id).toBe("o4");
    expect(capLoadedPages(pushed, starts, 11, "o5", list)).toBe(pushed);
  });

  it("capLoadedPages leaves a list within the bound, or with no page start within it", () => {
    const list = { ...emptyChatList(), today: chats("t", 5), older: chats("o", 10) };
    expect(capLoadedPages(list, new Map([["o0", "c"]]), 15)).toBe(list);
    expect(capLoadedPages(list, new Map([["o9", "c"]]), 8)).toBe(list);
    expect(capLoadedPages(list, new Map([["t0", "c"]]), 8)).toBe(list);
    expect(LOADED_DATED_CHATS_MAX).toBeGreaterThan(FIRST_PAGE_DATED_CHATS);
  });
});
