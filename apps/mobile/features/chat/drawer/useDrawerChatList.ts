import { useAccountSession } from "@/contexts/accountSession";
import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";

import {
  activeChatsFromGroups,
  insertNewChatsByRecency,
  patchChatListGroupsMany,
  removeChatFromGroups,
  removeChatsFromGroups,
} from "@/features/chat/model/listSections";
import {
  chatListChangedSinceRead,
  chatListRowsRemoved,
  fetchChatList,
  fetchMoreArchivedChats,
  fetchOlderChats,
  getCachedChatList,
  getChatListFetchedAt,
  isChatListDropped,
  isChatListFresh,
  noteChatListChanged,
  regroupCachedChatList,
  restoreChatList,
  subscribeChatList,
  updateChatListCache,
} from "@/features/chat/model/chatListCache";
import {
  publishChatChange,
  registerChatInserter,
  registerChatPatcher,
  registerChatRemover,
  subscribeChatTitleGenerating,
} from "@/features/chat/drawer/drawer";
import {
  drawerChatFetchMode,
  drawerPageTrim,
  emptyChatList,
  insertChatIntoGroups,
  shouldWarmClosedDrawerChatList,
} from "@/features/chat/drawer/drawerChatList";
import { useDrawerPaging } from "@/features/chat/drawer/useDrawerPaging";
import type { DrawerListView } from "@/features/chat/drawer/drawerListItems";
import { Chat, ChatList } from "@/lib/api";
import { onAppEvent } from "@/lib/appEvents";
import { getSessionGeneration } from "@/lib/auth/session";
import { isContextFresh } from "@/lib/cache/freshness";
import type { ResourceUpdate } from "@/lib/cache/sessionResource";
import { scheduleIdleTask } from "@/lib/scheduleIdle";
import { useReadFailureReport } from "@/hooks/useReadFailureReport";
import { useReconnectRefresh } from "@/lib/network/useReconnectRefresh";
import { useOnForeground } from "@/lib/foregroundRefresh";
import { useLatestRef } from "@/lib/latestRef";

type Params = { isDrawerOpen: boolean };

type Snapshot = { session: number; groups: ChatList };

/**
 * The rows to show for `session`: a list, or an edit of the rows shown now (the drawer's own
 * while a dropped list is not read again). Queued in order, so edits in one tick all land.
 */
function nextSnapshot(prev: Snapshot, session: number, data: ChatList | ResourceUpdate<ChatList>): Snapshot {
  const groups = typeof data === "function" ? data(prev.session === session ? prev.groups : emptyChatList()) : data;
  return prev.session === session && prev.groups === groups ? prev : { session, groups };
}

/** True while the component is mounted. */
function useMountedRef(): RefObject<boolean> {
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  return mounted;
}

/** Where the drawer's list is scrolled to: a re-read's cut, decided as it lands, spares it. */
function useListView() {
  const viewRef = useRef<DrawerListView>({ lastDated: null, atEnd: false });
  const noteListView = useCallback((view: DrawerListView) => { viewRef.current = view; }, []);
  return { viewRef, noteListView };
}

/** The drawer's chats, kept per account: the hourly token rotation reads nothing (NET-11). */
export function useDrawerChatList({ isDrawerOpen }: Params) {
  const { account, getToken } = useAccountSession();
  const session = getSessionGeneration();
  const [snapshot, setSnapshot] = useState<Snapshot>(() => ({ session, groups: emptyChatList() }));
  const groups = useMemo(() => snapshot.session === session && account ? snapshot.groups : emptyChatList(), [snapshot, session, account]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const hasLoadedOnceRef = useRef(false);
  const mountedRef = useMountedRef();
  const loadIdRef = useRef(0);
  const [, setTitlePendingTick] = useState(0);
  const reportFailure = useReadFailureReport();
  // Another account starts unloaded, and a load the last one started lands nowhere.
  useLayoutEffect(() => {
    hasLoadedOnceRef.current = false;
    loadIdRef.current++;
  }, [session]);
  const current = useCallback(() => mountedRef.current && session === getSessionGeneration(), [session, mountedRef]);
  useEffect(() => { setLoading(false); setRefreshing(false); setError(false); }, [session]);
  const { paging: olderPaging, readPage: readOlderPage, settleAfterFreshList: settleOlder } =
    useDrawerPaging({ session, current });
  const { paging: archivedPaging, readPage: readArchivedPage, settleAfterFreshList: settleArchived } =
    useDrawerPaging({ session, current });
  const openRef = useLatestRef(isDrawerOpen);
  const { viewRef, noteListView } = useListView();
  const allChats = useMemo(() => activeChatsFromGroups(groups), [groups]);

  const applyChatList = useCallback((data: ChatList | ResourceUpdate<ChatList>, fetched = true) => {
    if (!current()) return;
    setSnapshot((prev) => nextSnapshot(prev, session, data));
    if (fetched) hasLoadedOnceRef.current = true;
  }, [current, session]);
  const hydrateFromCache = useCallback(() => {
    if (!account || !current()) return false;
    // Under today's headings: a list from disk or from before midnight moves its chats.
    const cached = regroupCachedChatList();
    if (!cached) return false;
    const fetched = getChatListFetchedAt() != null;
    applyChatList(cached, fetched);
    return fetched;
  }, [account, current, applyChatList]);

  const load = useCallback(async (background = false, force = false, quiet = false) => {
    const token = getToken();
    if (!account || !token || !current()) return;
    if (!force && isChatListFresh() && hydrateFromCache()) return;
    const loadId = ++loadIdRef.current;
    if (!background) setLoading(true);
    setError(false);
    const result = await fetchChatList(token, { force, report: quiet ? undefined : reportFailure, trimPages: () => drawerPageTrim(openRef.current, viewRef.current) });
    if (!current() || loadId !== loadIdRef.current) return;
    // A failed read hands back the list already shown (one restored from disk, say): not loaded yet.
    if (result.data) applyChatList(getCachedChatList() ?? result.data, !result.error);
    if (result.data && !result.error) { settleOlder(); settleArchived(); }
    if (result.error && !background) setError(true);
    // The latest read ends the spinner, a background one too: it can overtake the drawer's own
    // (the read after Settings dropped the list), which then returns above and leaves it on.
    setLoading(false);
  }, [account, getToken, current, hydrateFromCache, applyChatList, reportFailure, settleOlder, settleArchived, openRef, viewRef]);

  /** Reads one page through `fetchPage` and shows the list it grew to. */
  const pageReader = useCallback(
    (fetchPage: (token: string) => Promise<ChatList | null>) => async () => {
      const token = getToken();
      if (!account || !token) return;
      const shown = await fetchPage(token) && getCachedChatList(); // as it is now: a delete can end as the page lands
      if (shown && current()) applyChatList(shown, false);
    },
    [account, getToken, current, applyChatList],
  );
  /** The next page of older dated chats, when the list's end comes into view (CLAR-12). */
  const loadOlderChats = useCallback(
    () => readOlderPage(pageReader(fetchOlderChats)), [readOlderPage, pageReader]);
  /** The next page of archived chats, from the archived section's "Show more" row. */
  const loadMoreArchivedChats = useCallback(
    () => readArchivedPage(pageReader(fetchMoreArchivedChats)), [readArchivedPage, pageReader]);

  const handleRefresh = useCallback(async () => {
    if (!account || !current()) return;
    setRefreshing(true);
    try { await load(false, true); }
    finally { if (current()) setRefreshing(false); }
  }, [account, current, load]);

  // A cold start paints the chats this account had last time while the list is read again.
  useEffect(() => {
    const token = getToken();
    if (!account || !token) return;
    let cancelled = false;
    void restoreChatList(token).then((restored) => {
      if (restored && !cancelled && current()) hydrateFromCache();
    });
    return () => { cancelled = true; };
  }, [account, getToken, current, hydrateFromCache]);

  // Idle warm is only for first paint. Closing the drawer never triggers a read.
  useEffect(() => {
    hydrateFromCache();
    if (!shouldWarmClosedDrawerChatList({ hasToken: Boolean(account), isDrawerOpen, hasLoadedOnce: hasLoadedOnceRef.current })) return;
    const token = getToken();
    if (!token) return;
    let cancelled = false;
    const cancelIdle = scheduleIdleTask(() => {
      if (cancelled || !current()) return;
      void fetchChatList(token).then(({ data, error }) => {
        if (!cancelled && current() && data) applyChatList(getCachedChatList() ?? data, !error);
      });
    });
    return () => { cancelled = true; cancelIdle(); };
  }, [account, getToken, isDrawerOpen, current, hydrateFromCache, applyChatList]);

  useListRereads({ isDrawerOpen, openRef, account, load, hydrateFromCache, hasLoadedOnceRef });

  const { patchChatInGroups, insertChatInGroups, removeChatFromGroupsById, ...bulkEdits } = useListEdits({ account, current, applyChatList, load, openRef });

  useEffect(() => {
    const unregisters = [
      registerChatPatcher(patchChatInGroups),
      registerChatInserter(insertChatInGroups),
      registerChatRemover(removeChatFromGroupsById),
    ];
    return () => unregisters.forEach((unregister) => unregister());
  }, [patchChatInGroups, insertChatInGroups, removeChatFromGroupsById]);
  useEffect(() => subscribeChatTitleGenerating(() => setTitlePendingTick((n) => n + 1)), []);

  return {
    loading, error, refreshing, groups, allChats, load, handleRefresh, noteListView,
    hasOlderChats: Boolean(groups.next_cursor), loadOlderChats, olderPaging,
    hasMoreArchived: Boolean(groups.archived_next_cursor), loadMoreArchivedChats, archivedPaging,
    patchChatInGroups, insertChatInGroups,
    removeChatFromGroupsById, ...bulkEdits,
  };
}

type RereadDeps = {
  isDrawerOpen: boolean;
  /** Whether the drawer is open now (`isDrawerOpen`, read in callbacks). */
  openRef: RefObject<boolean>;
  account: string | null;
  load: (background?: boolean, force?: boolean, quiet?: boolean) => Promise<void>;
  hydrateFromCache: () => boolean;
  hasLoadedOnceRef: RefObject<boolean>;
};

/**
 * When the drawer reads its list again, besides its own edits: its first open (with the
 * spinner), a later open once this phone changed a chat since the last read (a turn it
 * finished, a title, a pin or archive: `noteChatListChanged`) or once the rows are past their
 * stale window (`CHAT_LIST_STALE_MS`), a return from the background once the rows are stale
 * (another device may have started or renamed a chat) while the chat screen is in view (Home
 * shows the last chat; an open chat's header its title and flags, `useListedChat`), the chat
 * screen coming back over a screen that covered it after a return that skipped that read, and
 * the API back
 * after an outage while it is open. A read behind the rows warns of nothing when it fails, as
 * the closed drawer's warm-up: the user did not ask for it, and the rows stay.
 */
function useListRereads({ isDrawerOpen, openRef, account, load, hydrateFromCache, hasLoadedOnceRef }: RereadDeps) {
  // A read that just failed is not tried again for 20 s (an outage sent one per open).
  const failedAt = useRef<number | undefined>(undefined);
  const readBehind = useCallback((force: boolean) => {
    if (isContextFresh(failedAt.current)) return;
    const readAt = getChatListFetchedAt();
    void load(true, force, true).then(() => {
      if (getChatListFetchedAt() === readAt) failedAt.current = Date.now();
    });
  }, [load]);
  // A return past FOREGROUND_STALE_MS.chatList reads the list only while the chat screen, which
  // shows it, is in view: not under To-do, Settings, Memory or Library. The chat screen coming
  // back reads it then, if nothing has since the return.
  const inView = useRef(true);
  const skipped = useRef<{ readAt: number | undefined } | null>(null);
  const rereadStale = useCallback(() => {
    if (isChatListFresh()) return;
    if (openRef.current || inView.current) readBehind(false);
    else skipped.current = { readAt: getChatListFetchedAt() };
  }, [readBehind, openRef]);
  useFocusEffect(useCallback(() => {
    inView.current = true;
    const skip = skipped.current;
    skipped.current = null;
    if (skip && getChatListFetchedAt() === skip.readAt) readBehind(false);
    return () => { inView.current = false; };
  }, [readBehind]));
  useEffect(() => {
    hydrateFromCache();
    // A list dropped since (an unarchive in Settings) is read again: it was never fetched.
    const loadedOnce = hasLoadedOnceRef.current && getChatListFetchedAt() != null;
    const mode = drawerChatFetchMode({ isDrawerOpen, hasToken: Boolean(account), hasLoadedOnce: loadedOnce });
    if (mode === "full") void load();
    // The rows held are the list unless this phone changed a chat since it was read; then the
    // read is forced (the change is newer than any fresh copy), with its ETag as the safety net.
    // Past its stale window (20 s) it is read behind the rows too: a chat started or renamed on
    // another device showed only after a pull or a return from the background.
    else if (mode === "revalidate") {
      if (chatListChangedSinceRead()) readBehind(true);
      else if (!isChatListFresh()) readBehind(false);
    }
  }, [isDrawerOpen, account, load, readBehind, hydrateFromCache, hasLoadedOnceRef]);
  useOnForeground(rereadStale, Boolean(account));
  // The API back after an outage: the open drawer's chats, read as opening it reads them.
  useReconnectRefresh(() => void load(), { onScreen: () => openRef.current, readAt: getChatListFetchedAt });
}

/** What an inserted row tells others: a row with no title yet tells no one its title is gone
 * (the header may already hold it). */
function titled(chat: Chat): Partial<Chat> {
  const { title, ...untitled } = chat;
  return title?.trim() ? chat : untitled;
}

type ListEditDeps = {
  account: string | null;
  current: () => boolean;
  applyChatList: (data: ChatList | ResourceUpdate<ChatList>, fetched?: boolean) => void;
  load: (background?: boolean) => Promise<void>;
  openRef: RefObject<boolean>;
};

/**
 * The drawer's own edits to its list (patch, insert, remove), cached and published. A list
 * Settings dropped takes no edit until it is read again (`updateChatListCache`): the edit lands
 * on the rows shown, which an unarchive left in place. A drop that removed rows (Delete all,
 * Archive all) clears them here first, so an edit can never bring one back. Either drop reads
 * the list again: at once with the drawer open, else in the background, so Home's last chat
 * and a new chat's title poll have it without the drawer.
 */
function useListEdits({ account, current, applyChatList, load, openRef }: ListEditDeps) {
  useEffect(() => subscribeChatList(() => {
    if (!current() || !isChatListDropped()) return;
    if (chatListRowsRemoved()) applyChatList(emptyChatList(), false);
    if (openRef.current) void load();
    else scheduleIdleTask(() => void load(true));
  }), [current, applyChatList, load, openRef]);
  // One edit for many chats (a bulk archive or delete): the list is copied, cached and drawn once.
  const updateGroups = useCallback((changes: readonly (readonly [string, Partial<Chat> | null])[], update: (previous: ChatList) => ChatList) => {
    if (!account || !current() || changes.length === 0) return;
    applyChatList(updateChatListCache(update) ?? update, false);
    for (const [chatId, patch] of changes) {
      noteChatListChanged();
      publishChatChange(chatId, patch);
    }
  }, [account, current, applyChatList]);
  const patchChatsInGroups = useCallback((patches: readonly (readonly [string, Partial<Chat>])[]) => {
    const normalized = patches.map(([chatId, patch]) =>
      [chatId, patch.archived === true ? { ...patch, pinned: false } : patch] as const);
    updateGroups(normalized, (prev) => patchChatListGroupsMany(prev, normalized));
  }, [updateGroups]);
  const patchChatInGroups = useCallback((chatId: string, patch: Partial<Chat>) => {
    patchChatsInGroups([[chatId, patch]]);
  }, [patchChatsInGroups]);
  const insertChatInGroups = useCallback((chat: Chat) => {
    updateGroups([[chat.id, titled(chat)]], (prev) => insertChatIntoGroups(prev, chat));
  }, [updateGroups]);
  const insertChatsInGroups = useCallback((chats: readonly Chat[]) => {
    updateGroups(chats.map((chat) => [chat.id, titled(chat)] as const), (prev) => insertNewChatsByRecency(prev, chats));
  }, [updateGroups]);
  const removeChatFromGroupsById = useCallback((chatId: string) => {
    updateGroups([[chatId, null]], (prev) => removeChatFromGroups(prev, chatId));
  }, [updateGroups]);
  const removeChatsFromGroupsById = useCallback((chatIds: readonly string[]) => {
    const ids = new Set(chatIds);
    updateGroups(chatIds.map((chatId) => [chatId, null] as const), (prev) => removeChatsFromGroups(prev, ids));
  }, [updateGroups]);
  // A chat deleted elsewhere (Settings' archived chats) leaves only its own row. Every chat
  // deleted ("all") comes with a list drop that removed rows, which clears them (useListEdits).
  useEffect(() => onAppEvent("chatsDeleted", ({ chatIds }) => {
    if (chatIds !== "all") removeChatsFromGroupsById(chatIds);
  }), [removeChatsFromGroupsById]);
  return {
    patchChatInGroups, patchChatsInGroups, insertChatInGroups, insertChatsInGroups,
    removeChatFromGroupsById, removeChatsFromGroupsById,
  };
}
