import type { Chat, ChatList } from "@/lib/api";
import { startOfDay } from "@/lib/datetime/calendarGrid";

/** Date buckets returned by GET /chats (matches backend RECENCY_BUCKETS). */
export const CHAT_DATE_SECTIONS = [
  "today",
  "yesterday",
  "last_7_days",
  "this_month",
  "older",
] as const;

type ChatDateSection = (typeof CHAT_DATE_SECTIONS)[number];

export const PINNED_CHAT_SECTION = "pinned" as const;
export const ARCHIVED_CHAT_SECTION = "archived" as const;

export type ChatListSectionKey =
  | typeof PINNED_CHAT_SECTION
  | ChatDateSection
  | typeof ARCHIVED_CHAT_SECTION;

/** Every section of the list, in the order the drawer reads them. */
const LIST_SECTIONS = [PINNED_CHAT_SECTION, ...CHAT_DATE_SECTIONS, ARCHIVED_CHAT_SECTION] as const;

export function emptyChatList(): ChatList {
  return {
    pinned: [],
    today: [],
    yesterday: [],
    last_7_days: [],
    this_month: [],
    older: [],
    archived: [],
  };
}

export function activeChatsFromGroups(groups: ChatList): Chat[] {
  return [
    ...groups.pinned,
    ...groups.today,
    ...groups.yesterday,
    ...groups.last_7_days,
    ...groups.this_month,
    ...groups.older,
  ];
}

export function allChatsFromGroups(groups: ChatList): Chat[] {
  return [...activeChatsFromGroups(groups), ...groups.archived];
}

export function removeChatFromGroups(groups: ChatList, chatId: string): ChatList {
  return removeChatsFromGroups(groups, new Set([chatId]));
}

/** The server's day buckets (`group_by_recency`), in the phone's zone, which its list reads send. */
export function chatRecencySection(chat: Chat, now = new Date()): ChatDateSection {
  const today = startOfDay(now);
  const yesterday = startOfDay(now, -1);
  const week = startOfDay(now, -7);
  const month = new Date(now.getFullYear(), now.getMonth(), 1);
  const updated = new Date(chat.updated_at).getTime();
  if (updated >= today.getTime()) return "today";
  if (updated >= yesterday.getTime()) return "yesterday";
  if (updated >= week.getTime()) return "last_7_days";
  if (updated >= month.getTime()) return "this_month";
  return "older";
}

/** What a `Date` cuts off the server's time: its digits past the milliseconds. */
const pastMs = (chat: Chat) => (/\.\d{3}(\d+)/.exec(chat.updated_at)?.[1] ?? "").padEnd(6, "0");

/** The server's order: newest first, to the microsecond; equally dated chats by id. */
const newerFirst = (a: Chat, b: Chat, time: (chat: Chat) => number) =>
  time(b) - time(a) || Number(pastMs(b)) - Number(pastMs(a)) || b.id.localeCompare(a.id);

/** `chats` newest first (ties by id), each date parsed once; only equal ones are read again. */
function sortedNewestFirst(chats: Chat[]): Chat[] {
  const times = new Map<Chat, number>();
  const time = (chat: Chat) => {
    let at = times.get(chat);
    if (at === undefined) {
      at = Date.parse(chat.updated_at);
      times.set(chat, at);
    }
    return at;
  };
  return chats.sort((a, b) => newerFirst(a, b, time));
}

/**
 * The dated chats under the headings they have now, in the phone's zone. A list read
 * earlier keeps the day and zone it was grouped in: the disk copy a cold start paints
 * (written before a flight, or yesterday) and a list held in memory across midnight,
 * while the chats the phone inserts are filed by the day now. The same list back when
 * no chat moves.
 */
export function regroupChatsByRecency(groups: ChatList, now = new Date()): ChatList {
  const sections = Object.fromEntries(CHAT_DATE_SECTIONS.map((key) => [key, [] as Chat[]])) as
    Record<ChatDateSection, Chat[]>;
  let moved = false;
  for (const key of CHAT_DATE_SECTIONS) {
    for (const chat of groups[key]) {
      const section = chatRecencySection(chat, now);
      moved ||= section !== key;
      sections[section].push(chat);
    }
  }
  if (!moved) return groups;
  // Chats filed on different days can meet in one section out of order.
  for (const key of CHAT_DATE_SECTIONS) sortedNewestFirst(sections[key]);
  return { ...groups, ...sections };
}

/**
 * `page` under the rows `shown`, but above any of them older than it: a chat already there from
 * further down (unpinned, taken out of the archive). Under that chat, its months came out of
 * order. Neither list's own order changes.
 */
export function joinedNewestFirst(shown: Chat[], page: Chat[]): Chat[] {
  if (!page.length) return shown;
  const time = (chat: Chat) => Date.parse(chat.updated_at);
  const before = (a: Chat, b: Chat) => newerFirst(a, b, time) < 0;
  let above = shown.length;
  while (above > 0 && before(page[0], shown[above - 1])) above -= 1;
  const joined = shown.slice(0, above);
  const older = shown.slice(above);
  for (const chat of page) {
    while (older.length && before(older[0], chat)) joined.push(older.shift()!);
    joined.push(chat);
  }
  return [...joined, ...older];
}

const PAGE_HOMES = { dated: CHAT_DATE_SECTIONS, archived: [ARCHIVED_CHAT_SECTION] } as const;

/**
 * Which of a page's chats join `groups`, and `groups` without the stale row each leaves. One that
 * stood in another section (pinned, archived, a date) when the page was asked for, `asked`, and does
 * still, was moved on another device: the page is newer. One put there since stays; so does one of
 * a list read since (`reread`), unless its row is the same one, which that read did not reach.
 */
function pageJoins(groups: ChatList, asked: ChatList, reread: boolean, page: keyof typeof PAGE_HOMES) {
  const home: readonly (typeof LIST_SECTIONS)[number][] = PAGE_HOMES[page];
  const away = LIST_SECTIONS.filter((key) => !home.includes(key));
  const sections = (list: ChatList, keys: typeof home) =>
    new Map(keys.flatMap((key) => list[key].map((chat) => [chat.id, { chat, key }] as const)));
  const [here, elsewhere, before] = [sections(groups, home), sections(groups, away), sections(asked, away)];
  const stayed = (id: string) => {
    const [now, then] = [elsewhere.get(id), before.get(id)];
    return !now || now.chat === then?.chat || (!reread && now.key === then?.key);
  };
  const joins = (chat: Chat) => !here.has(chat.id) && stayed(chat.id);
  const without = (rows: Chat[]) => {
    const moved = new Set(rows.filter((chat) => elsewhere.has(chat.id) && joins(chat)).map((chat) => chat.id));
    const next = { ...groups };
    if (moved.size) for (const key of away) next[key] = groups[key].filter((chat) => !moved.has(chat.id));
    return next;
  };
  return { joins, without };
}

/** A page of older dated chats joins the list, newest first (CLAR-12). */
export function appendOlderChats(groups: ChatList, older: ChatList, asked: ChatList = groups, reread = false): ChatList {
  const { joins, without } = pageJoins(groups, asked, reread, "dated");
  const next = without(CHAT_DATE_SECTIONS.flatMap((key) => older[key]));
  for (const key of CHAT_DATE_SECTIONS) next[key] = joinedNewestFirst(groups[key], older[key].filter(joins));
  return { ...next, next_cursor: older.next_cursor ?? null };
}

/** The dated chats the server's first page holds (`DEFAULT_CHAT_LIST_LIMIT`), and its archived ones. */
export const FIRST_PAGE_DATED_CHATS = 200;
export const FIRST_PAGE_ARCHIVED_CHATS = 50;

/**
 * What a cold start paints: the list cut to the server's first page (the newest dated chats,
 * every pinned one, the newest archived). Pages read further down stay in memory for the
 * session and are read again from the server; writing them made each save copy every chat
 * ever scrolled to. The same list back when nothing is cut. A cursor written with it is never
 * read back (`readStoredChatList` restores the groups only): a restored list reads on from the
 * first read's cursor.
 */
export function firstPageOf(groups: ChatList): ChatList {
  const archivedCut = groups.archived.length > FIRST_PAGE_ARCHIVED_CHATS;
  const next = datedCutAt(groups, FIRST_PAGE_DATED_CHATS);
  if (next === groups && !archivedCut) return groups;
  return { ...next, archived: groups.archived.slice(0, FIRST_PAGE_ARCHIVED_CHATS) };
}

/** The dated chats cut to the first ``count`` in order (sections in turn); the same list when none go. */
function datedCutAt(groups: ChatList, count: number): ChatList {
  let left = count;
  let cut = false;
  const next: ChatList = { ...groups };
  for (const key of CHAT_DATE_SECTIONS) {
    cut ||= groups[key].length > left;
    next[key] = groups[key].slice(0, left);
    left -= next[key].length;
  }
  return cut ? next : groups;
}

/**
 * How a re-read may cut the pages read below its first: through `keepThrough`, the last dated
 * chat the drawer's list shows (null: none), never above it.
 */
export type PageTrim = { keepThrough: string | null };

/** The dated chats a session holds in memory before a re-read drops the oldest pages read. */
export const LOADED_DATED_CHATS_MAX = 1000;

/**
 * The list past ``max`` dated chats, cut where a page of older chats read this session began
 * (``pageStarts``: a page's first chat, and the cursor that read it), at the last such start
 * within ``max``: that cursor becomes the list's, so scrolling down reads those chats again.
 * Never at or above ``keepThrough`` (the last dated chat on screen, in ``shown``, the list the
 * drawer showed): the cut moves no row the user is reading. When that row has left the dated
 * chats or moved up since (deleted, pinned, or written in elsewhere), the rows that were above
 * it are no longer found by it, so every page stays. The same list when it is within ``max``,
 * or no page it read starts there.
 */
export function capLoadedPages(
  groups: ChatList,
  pageStarts: ReadonlyMap<string, string>,
  max = LOADED_DATED_CHATS_MAX,
  keepThrough: string | null = null,
  shown: ChatList = groups,
): ChatList {
  const rows = CHAT_DATE_SECTIONS.flatMap((key) => groups[key]);
  if (rows.length <= max) return groups;
  const floor = keepThrough === null ? 1 : floorBelow(rows, shown, keepThrough);
  if (floor === null) return groups;
  for (let at = max; at >= floor; at -= 1) {
    const cursor = pageStarts.get(rows[at].id);
    if (cursor) return { ...datedCutAt(groups, at), next_cursor: cursor };
  }
  return groups;
}

/**
 * The first place a cut may fall: below ``keepThrough`` in ``rows``. Null (no cut) when it is
 * gone from them, or stands higher than it did in ``shown``: the rows the user read above it
 * have moved below it.
 */
function floorBelow(rows: readonly Chat[], shown: ChatList, keepThrough: string): number | null {
  const at = rows.findIndex((chat) => chat.id === keepThrough);
  const was = CHAT_DATE_SECTIONS.flatMap((key) => shown[key]).findIndex((chat) => chat.id === keepThrough);
  if (at < 0 || at < was) return null;
  return at + 1;
}

/** `list` with only the chats `page` holds: an edit may have added one (a new chat). */
export function rowsIn(list: ChatList, page: ChatList): ChatList {
  const held = new Set(allChatsFromGroups(page).map((chat) => chat.id));
  const next = { ...list };
  for (const key of LIST_SECTIONS) {
    next[key] = list[key].filter((chat) => held.has(chat.id));
  }
  return next;
}

/** Whether two lists hold the same rows, each the same object, in the same order. */
export function sameChatRows(a: ChatList, b: ChatList): boolean {
  return LIST_SECTIONS.every(
    (key) => a[key].length === b[key].length && a[key].every((chat, index) => chat === b[key][index]),
  );
}

/** A page of archived chats joins the archived section, newest first (as `appendOlderChats`). */
export function appendArchivedChats(groups: ChatList, page: ChatList, asked: ChatList = groups, reread = false): ChatList {
  const { joins, without } = pageJoins(groups, asked, reread, "archived");
  return {
    ...without(page.archived),
    archived: joinedNewestFirst(groups.archived, page.archived.filter(joins)),
    archived_next_cursor: page.archived_next_cursor ?? null,
  };
}

/** The same row: a chat edited since (renamed, written to) is not where the old page put it. */
const sameRow = (a: Chat) => (b: Chat) => a.id === b.id && a.updated_at === b.updated_at;

/**
 * The rows `shown` holds past the end of a fresh first page: those after the page's last row,
 * when `shown` holds that row unchanged (the page still leads into them), less any the page
 * holds itself. Null when the page is the whole list or no longer leads into the rows below.
 */
function rowsBelow<R extends { chat: Chat }>(shown: R[], page: R[], more: unknown, inPage: Set<string>): R[] | null {
  const last = page.at(-1);
  if (!more || !last) return null;
  const at = shown.findIndex((row) => sameRow(last.chat)(row.chat));
  if (at < 0) return null;
  const below = shown.slice(at + 1).filter((row) => !inPage.has(row.chat.id));
  return below.length ? below : null;
}

/**
 * A fresh first page over a list that read further (older dated chats, archived "Show
 * more"): it replaces only what it covers, and the pages read below it stay, with their
 * cursor. A re-read put the list back to its first page, under the user's thumb.
 */
export function keepLoadedPages(shown: ChatList, fresh: ChatList): ChatList {
  const inPage = new Set(allChatsFromGroups(fresh).map((chat) => chat.id));
  const dated = (groups: ChatList) => CHAT_DATE_SECTIONS.flatMap((key) => groups[key].map((chat) => ({ chat, key })));
  const next: ChatList = { ...fresh };
  const olderRows = rowsBelow(dated(shown), dated(fresh), fresh.next_cursor, inPage);
  if (olderRows) {
    for (const key of CHAT_DATE_SECTIONS) next[key] = [...fresh[key]];
    for (const { chat, key } of olderRows) next[key].push(chat);
    next.next_cursor = shown.next_cursor ?? null;
  }
  const archive = (groups: ChatList) => groups.archived.map((chat) => ({ chat }));
  const archivedRows = rowsBelow(archive(shown), archive(fresh), fresh.archived_next_cursor, inPage);
  if (archivedRows) {
    next.archived = [...fresh.archived, ...archivedRows.map(({ chat }) => chat)];
    next.archived_next_cursor = shown.archived_next_cursor ?? null;
  }
  return next;
}

function sectionFor(chat: Chat): ChatListSectionKey {
  return chat.archived ? ARCHIVED_CHAT_SECTION : chat.pinned ? PINNED_CHAT_SECTION : chatRecencySection(chat);
}

/**
 * `groups` with each chat removed, each row edited, and each chat inserted
 * under the heading it belongs to, in one pass: what removing, patching and
 * inserting them one at a time gives (a section that takes a chat is sorted
 * whole either way, and newest-first is one order), without copying and
 * sorting the list once per chat.
 */
function editChatListGroups(
  groups: ChatList,
  remove: ReadonlySet<string>,
  replace: ReadonlyMap<string, Chat>,
  insert: readonly Chat[],
): ChatList {
  const next: ChatList = { ...groups };
  for (const key of LIST_SECTIONS) {
    next[key] = groups[key].flatMap((row) => (remove.has(row.id) ? [] : [replace.get(row.id) ?? row]));
  }
  const filled = new Set<ChatListSectionKey>();
  for (const chat of insert) {
    const key = sectionFor(chat);
    next[key].push(chat);
    filled.add(key);
  }
  for (const key of filled) sortedNewestFirst(next[key]);
  return next;
}

/**
 * Each patch applied to its chat's row, for one chat or many (a bulk archive): archiving
 * clears the pin, and a row whose pin, archive or date changed moves under its heading,
 * newest first. The same result as patching the chats one after another.
 */
export function patchChatListGroupsMany(
  groups: ChatList,
  patches: readonly (readonly [string, Partial<Chat>])[],
): ChatList {
  if (new Set(patches.map(([id]) => id)).size !== patches.length) {
    return patches.reduce((list, entry) => patchChatListGroupsMany(list, [entry]), groups);
  }
  const rows = new Map<string, Chat>();
  for (const row of allChatsFromGroups(groups)) if (!rows.has(row.id)) rows.set(row.id, row);
  const moved = new Set<string>();
  const replace = new Map<string, Chat>();
  const insert: Chat[] = [];
  for (const [id, patch] of patches) {
    const chat = rows.get(id);
    if (!chat) continue;
    const updated = { ...chat, ...patch };
    if (patch.archived === true) updated.pinned = false;
    if (updated.pinned !== chat.pinned || updated.archived !== chat.archived || updated.updated_at !== chat.updated_at) {
      moved.add(id);
      insert.push(updated);
    } else {
      replace.set(id, updated);
    }
  }
  if (moved.size === 0 && replace.size === 0) return groups;
  return editChatListGroups(groups, moved, replace, insert);
}

/** `removeChatFromGroups` for many chats at once. */
export function removeChatsFromGroups(groups: ChatList, chatIds: ReadonlySet<string>): ChatList {
  return editChatListGroups(groups, chatIds, new Map(), []);
}

/** Each of `chats` the list does not hold yet (the first of each id), under its heading, newest first. */
export function insertNewChatsByRecency(groups: ChatList, chats: readonly Chat[]): ChatList {
  const listed = new Set(allChatsFromGroups(groups).map((row) => row.id));
  const insert: Chat[] = [];
  for (const chat of chats) {
    if (listed.has(chat.id)) continue;
    listed.add(chat.id);
    insert.push(chat);
  }
  return insert.length === 0 ? groups : editChatListGroups(groups, new Set(), new Map(), insert);
}
