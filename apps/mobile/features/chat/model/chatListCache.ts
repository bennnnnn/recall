import { api, type Chat, type ChatList } from "@/lib/api";
import { getSessionGeneration, requireTokenSession } from "@/lib/auth/session";
import { abandonActiveChatIfDeleted } from "@/features/chat/drawer/drawer";
import { clearKnownAssistantChats } from "@/features/chat/model/draftLogic";
import {
  allChatsFromGroups,
  appendArchivedChats,
  CHAT_DATE_SECTIONS,
  appendOlderChats,
  capLoadedPages,
  emptyChatList,
  firstPageOf,
  keepLoadedPages,
  regroupChatsByRecency,
  rowsIn,
  sameChatRows,
  type PageTrim,
} from "@/features/chat/model/listSections";
import {
  SessionResourceCache,
  type FailureReporter,
  type ResourceResult,
  type ResourceUpdate,
} from "@/lib/cache/sessionResource";
import { CHAT_LIST_STALE_MS } from "@/features/chat/drawer/drawerChatList";
import { emitAppEvent, onAppEvent } from "@/lib/appEvents";
import { scheduleIdleTask } from "@/lib/scheduleIdle";
import { tokenSubject } from "@/lib/auth/tokenSubject";

export { joinedNewestFirst } from "@/features/chat/model/listSections";

type ListSession = {
  createdChat?: Chat;
  /** The signed-in account; the file is written for it. */
  owner?: string;
  /** The list the file holds now: read back from it, or last written to it (its first page). */
  stored?: ChatList;
  restore?: Promise<boolean>;
  saveQueued?: boolean;
  /**
   * Set when a change to many chats dropped the list (`invalidateChatListCache`): "rows-removed"
   * when that change took away rows a screen shows (Delete all, Archive all).
   */
  dropped?: "rows-kept" | "rows-removed";
  /** Chats this phone changed (`noteChatListChanged`), and how many of those the last read saw. */
  changes?: number;
  changesRead?: number;
  /** New chats whose title this phone waited for and did not get, each until when it is read for. */
  untitled?: Map<string, number>;
  /** Each page of older chats read this session: its first chat, and the cursor that read it. */
  pageStarts?: Map<string, string>;
  /** The edits made since each running page read began: its page may predate them. */
  pageReads?: Set<ResourceUpdate<ChatList>[]>;
};

const LIST = "chats";
const resource = new SessionResourceCache<typeof LIST, ChatList, ListSession>({
  staleMs: CHAT_LIST_STALE_MS,
  // The first chat is inserted before the first full read and must not count as one. A
  // dropped list is unknown: an edit then waits for the read, never makes a list of its own.
  empty: (): ChatList | undefined => (resource.state().dropped ? undefined : emptyChatList()),
  sessionState: () => ({}),
});
resource.subscribe(saveSoon);
// A picture saved into a chat moved that chat up the list.
onAppEvent("attachmentAdded", () => noteChatListChanged());

/** The file layer loads expo-file-system: only a restore or a write needs it. */
const listFile = () => import("@/features/chat/model/chatListFile");

/** The account a token of this session belongs to; null for a token another session holds. */
function ownerOf(token: string): string | null {
  try {
    requireTokenSession(token);
  } catch {
    return null;
  }
  const owner = tokenSubject(token);
  if (owner) resource.state().owner ??= owner;
  return owner;
}

/**
 * Write the list's first page (`firstPageOf`) to disk once the phone is idle, for a cold
 * start to paint: a list this session read, or restored and then edited. A list that only
 * holds edits made before any read is not the account's list and is never written, and a
 * page of older chats read below the first changes nothing the file holds.
 */
function saveSoon(): void {
  const state = resource.state();
  if (state.saveQueued) return;
  state.saveQueued = true;
  const current = resource.lease();
  scheduleIdleTask(() => {
    state.saveQueued = false;
    const whole = resource.get(LIST);
    if (!current() || !state.owner || !whole) return;
    if (resource.fetchedAt(LIST) === undefined && state.stored === undefined) return;
    const list = firstPageOf(whole);
    if (state.stored && sameChatRows(list, state.stored)) return;
    state.stored = list;
    const owner = state.owner;
    void listFile().then((file) => file.writeStoredChatList(owner, list)).catch(() => {});
  });
}

/**
 * Show the chats this account had last time while the drawer reads them again:
 * a cold start paints the drawer at once. The restored list is never fresh, so
 * that read still happens, and it never replaces one already read or edited.
 */
export function restoreChatList(token: string): Promise<boolean> {
  const owner = ownerOf(token);
  if (!owner) return Promise.resolve(false);
  const state = resource.state();
  state.restore ??= (async () => {
    const session = getSessionGeneration();
    const current = resource.lease();
    const list = await listFile().then((file) => file.readStoredChatList(owner)).catch(() => null);
    if (!list || !current() || !resource.seed(LIST, list, session)) return false;
    state.stored = list;
    return true;
  })();
  return state.restore;
}

/** POST /chats body — first reply inserts the drawer row without GET /chats/{id}. */
export function rememberCreatedChat(chat: Chat): void {
  resource.state().createdChat = chat;
}

export function peekCreatedChat(id: string): Chat | undefined {
  const chat = resource.state().createdChat;
  return chat?.id === id ? chat : undefined;
}

export function getCachedChatList(): ChatList | undefined {
  return resource.get(LIST);
}

/** Called on every change to the cached list (read with `getCachedChatList`). */
export function subscribeChatList(listener: () => void): () => void {
  return resource.subscribe(listener);
}

/** Whether the list read holds every archived chat; undefined with none read (dropped, or the
 * disk's copy, which keeps the first page's and no cursor). */
export function allArchivedListed(): boolean | undefined {
  const list = getCachedChatList();
  return list && getChatListFetchedAt() !== undefined ? !list.archived_next_cursor : undefined;
}

/**
 * The cached list with each dated chat under the heading it has now, in the phone's
 * zone (`regroupChatsByRecency`): a list restored from disk or held across midnight.
 * An edit, so a read running now and the disk copy keep it too.
 */
export function regroupCachedChatList(): ChatList | undefined {
  const list = resource.get(LIST);
  if (!list || regroupChatsByRecency(list) === list) return list;
  return resource.update(LIST, (current) => regroupChatsByRecency(current));
}

/** Drawer row already has title / pin / class id — skip GET /chats/{id}. */
export function getCachedChat(id: string): Chat | undefined {
  return getCachedChats([id]).get(id);
}

/** `getCachedChat` for many ids: the list read once. */
export function getCachedChats(ids: readonly string[]): Map<string, Chat> {
  const list = getCachedChatList();
  const wanted = new Set(ids);
  const found = new Map<string, Chat>();
  for (const chat of list ? allChatsFromGroups(list) : []) {
    if (wanted.has(chat.id) && !found.has(chat.id)) found.set(chat.id, chat);
  }
  return found;
}

/**
 * The drawer row as the server sent it this session. A list restored from disk
 * paints the drawer, but its titles may predate a rename on another device.
 */
export function getFetchedChat(id: string): Chat | undefined {
  return getChatListFetchedAt() != null ? getCachedChat(id) : undefined;
}

export function getChatListFetchedAt(): number | undefined {
  return resource.fetchedAt(LIST);
}

export function isChatListFresh(): boolean {
  return resource.isFresh(LIST);
}

/** Tests only: a completed read of `data`, already in the cache. The app fills it with `fetchChatList`. */
export function seedChatListCacheForTest(data: ChatList): void {
  resource.set(LIST, data);
}

/** Tests only: the first chat of each older page this session still holds. */
export function chatListPageStartsForTest(): string[] {
  return [...(resource.state().pageStarts?.keys() ?? [])];
}

/**
 * Replay edits over an already-running read so it cannot restore a deleted/old row. After a
 * drop it returns nothing until the list is read again: the edit only rides on a read running.
 * Built on an empty list, the drawer showed only the chats touched since an unarchive, and
 * built on the rows shown, Delete all brought its chats back (iOS Simulator, 2026-11-07).
 */
export function updateChatListCache(update: ResourceUpdate<ChatList>): ChatList | undefined {
  for (const edits of resource.state().pageReads ?? []) edits.push(update);
  return resource.update(LIST, update);
}

/**
 * Read a page below the list and `join` it to the list, with the edits made while it was read
 * made again on its rows (never on the list's own, which a refresh may have made newer since).
 * Without them a chat deleted meanwhile came back with its page. The edits are taken until the
 * page is in the list: one made between the two was on neither. Null when the list was dropped
 * (another account, an unarchive, a delete): the page may hold that chat, and the first page read
 * again can end on the same cursor.
 */
async function readPage(
  read: () => Promise<ChatList>, join: (list: ChatList, page: ChatList) => ChatList,
): Promise<ChatList | null> {
  const session = getSessionGeneration();
  const current = resource.lease();
  const state = resource.state();
  const edits: ResourceUpdate<ChatList>[] = [];
  state.pageReads ??= new Set();
  state.pageReads.add(edits);
  try {
    const page = await read();
    if (!current()) return null;
    const edited = rowsIn(edits.reduce((held, edit) => edit(held), page), page);
    return resource.update(LIST, (list) => join(list, edited), session) ?? null;
  } finally {
    state.pageReads.delete(edits);
  }
}

/**
 * Sign-out, or a change to many chats at once: forget the list, on disk too. The drawer reads
 * it again (in the background, so Home's last chat comes back), keeping the rows it shows
 * meanwhile (an unarchive left every one in place), unless `rowsRemoved` says the change
 * took them away (Delete all, Archive all): then it drops them too, so none comes back.
 */
export function invalidateChatListCache({ rowsRemoved = false } = {}): Promise<void> {
  resource.invalidate({ dropped: rowsRemoved ? "rows-removed" : "rows-kept" });
  clearKnownAssistantChats();
  return listFile().then((file) => file.clearStoredChatList()).catch(() => {});
}

/**
 * A chat deleted outside the chat screens (Settings' archived chats) goes as the drawer's own
 * delete takes it: its row, saved thread and files (`chatsDeleted`), the open chat if it is
 * that one, and the list read again with every other row kept.
 */
export function forgetDeletedChat(chatId: string): Promise<void> {
  emitAppEvent("chatsDeleted", { chatIds: [chatId] });
  abandonActiveChatIfDeleted([chatId]);
  return invalidateChatListCache();
}

/**
 * Every chat deleted (Settings' Delete all chats) goes as the drawer's own delete takes one:
 * every row and saved thread (`chatsDeleted` with `"all"`), unsent messages to New chat's
 * composer, the open chat, which gives way to New chat, and the list read again. Library files
 * stay (the server keeps them); the Library's list is read again.
 */
export function forgetAllChats(): Promise<void> {
  emitAppEvent("chatsDeleted", { chatIds: "all" });
  abandonActiveChatIfDeleted("all");
  return invalidateChatListCache({ rowsRemoved: true });
}

/**
 * This phone changed a chat the list shows: a turn it finished (the chat moves up), a title it
 * received, a pin, an archive, a delete. The drawer reads the list again on its next open; until
 * then, and with nothing changed, it shows the list it holds (2026-11-08: a GET /chats on every
 * open, ten in one run, nearly all 304).
 */
export function noteChatListChanged(): void {
  const state = resource.state();
  state.changes = (state.changes ?? 0) + 1;
}

/** How long a new chat's missing title keeps the drawer reading the list on each open. */
const UNTITLED_READ_MS = 2 * 60_000;

/**
 * A new chat's title did not come (the topic job ran late): each drawer open reads the list
 * again until the chat's row has one, for two minutes at most. A read made before the title
 * was written left the row "New chat" for good.
 */
export function noteChatTitleMissing(chatId: string): void {
  const state = resource.state();
  state.untitled ??= new Map();
  state.untitled.set(chatId, Date.now() + UNTITLED_READ_MS);
  noteChatListChanged();
}

/** A chat changed since the last read of the list began, or a new chat still has no title. */
export function chatListChangedSinceRead(): boolean {
  const state = resource.state();
  if ((state.changes ?? 0) !== (state.changesRead ?? 0)) return true;
  for (const [chatId, until] of state.untitled ?? []) {
    if (Date.now() < until && !getCachedChat(chatId)?.title?.trim()) return true;
    state.untitled?.delete(chatId);
  }
  return false;
}

/** The list was dropped (`invalidateChatListCache`) and is not read since. */
export function isChatListDropped(): boolean {
  return resource.get(LIST) === undefined && resource.state().dropped !== undefined;
}

/** The rows a screen shows were removed with the list (Delete all), and it is not read since. */
export function chatListRowsRemoved(): boolean {
  return isChatListDropped() && resource.state().dropped === "rows-removed";
}

/**
 * Read the list's first page. The pages this session read below it stay; with `trimPages` only
 * up to `LOADED_DATED_CHATS_MAX`, and only as it answers when the read lands (the drawer may
 * have opened meanwhile): null keeps every page.
 */
export async function fetchChatList(
  token: string,
  opts?: { force?: boolean; report?: FailureReporter; trimPages?: () => PageTrim | null },
): Promise<ResourceResult<ChatList>> {
  const result = await resource.fetch(LIST, token, async () => {
    // This account's session state: a read that lands after a switch edits nothing of the next one's.
    const state = resource.state();
    // A change made while this read runs may not be in it: it stays to read.
    const changes = state.changes ?? 0;
    const data = await api.listChats(token);
    state.changesRead = changes;
    const fresh = { ...data, archived: data.archived ?? [] };
    // GET /chats is the first page: the pages this session read below it stay (a restored list's do not).
    const shown = resource.fetchedAt(LIST) === undefined ? undefined : resource.get(LIST);
    if (!shown) return fresh;
    const kept = keepLoadedPages(shown, fresh);
    const trim = opts?.trimPages?.() ?? null;
    return trim ? keepPagesWithin(kept, state, trim.keepThrough, shown) : kept;
  }, opts);
  if (!result.error) ownerOf(token);
  return result;
}

/**
 * ``list`` within the session's bound (the oldest pages read past it go, read again on
 * scrolling down), and the page starts it no longer holds forgotten.
 */
function keepPagesWithin(list: ChatList, state: ListSession, keepThrough: string | null, shown: ChatList): ChatList {
  const starts = state.pageStarts;
  if (!starts?.size) return list;
  const capped = capLoadedPages(list, starts, undefined, keepThrough, shown);
  const held = new Set(allChatsFromGroups(capped).map((chat) => chat.id));
  for (const id of starts.keys()) if (!held.has(id)) starts.delete(id);
  return capped;
}

/** Where a page read with ``cursor`` begins, for `capLoadedPages` to cut there. */
function notePageStart(older: ChatList, cursor: string): void {
  const first = CHAT_DATE_SECTIONS.map((key) => older[key][0]).find(Boolean);
  if (!first) return;
  const state = resource.state();
  state.pageStarts ??= new Map();
  state.pageStarts.set(first.id, cursor);
}

/** Whether the first page is read again after this call. */
function rereadSince(): () => boolean {
  const at = getChatListFetchedAt();
  return () => getChatListFetchedAt() !== at;
}

/**
 * Read the next page of older dated chats into the cached list; null when there is none.
 * A refresh that landed meanwhile changed the cursor, and the page is dropped.
 */
export async function fetchOlderChats(token: string): Promise<ChatList | null> {
  const asked = getCachedChatList();
  const reread = rereadSince();
  const cursor = asked?.next_cursor;
  if (!cursor) return null;
  const session = getSessionGeneration();
  const joined = await readPage(() => api.listOlderChats(token, cursor), (list, older) => {
    if (list.next_cursor !== cursor) return list;
    notePageStart(older, cursor);
    return appendOlderChats(list, older, asked, reread());
  });
  if (joined || session !== getSessionGeneration()) return joined;
  // Dropped under the read (an unarchive): the list's end asks once a cursor, so it is read again
  // here, or its spinner never went.
  if (!getCachedChatList()) {
    const { error } = await fetchChatList(token);
    if (error) throw error;
  }
  return fetchOlderChats(token);
}

/** A "next page" read's state, in the drawer and in Archived chats: reading, or failed and
 * waiting for Retry. */
export type ChatListPaging = "idle" | "loading" | "failed";

/**
 * Read the next page of archived chats into the cached list; null when there is none.
 * Past the drawer's first page they were out of reach (only the newest 50 were listed).
 */
export async function fetchMoreArchivedChats(token: string): Promise<ChatList | null> {
  const asked = getCachedChatList();
  const reread = rereadSince();
  const cursor = asked?.archived_next_cursor;
  if (!cursor) return null;
  return readPage(async () => {
    const { items, next_cursor } = await api.listArchivedChats(token, cursor);
    return { ...emptyChatList(), archived: items, archived_next_cursor: next_cursor };
  }, (list, page) => (list.archived_next_cursor === cursor ? appendArchivedChats(list, page, asked, reread()) : list));
}
