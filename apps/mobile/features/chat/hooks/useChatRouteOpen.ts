import { useEffect, useRef, type Dispatch, type MutableRefObject, type RefObject, type SetStateAction } from "react";

import type { IconName } from "@/ui/icons/names";

import { useComposerDraftApiOptional } from "@/features/chat/context/ComposerDraftContext";
import { api, type Chat, type Message } from "@/lib/api";
import { isStaleAnchor } from "@/features/chat/hooks/useChatPaging";
import { isGone } from "@/lib/api/gone";
import { forgetGoneChat } from "@/features/chat/model/chatGone";
import { getSessionGeneration } from "@/lib/auth/session";
import { sayUnlessOffline } from "@/lib/network/connectionLine";
import { getCachedChat, getFetchedChat } from "@/features/chat/model/chatListCache";
import {
  cachedChatPageFetchedAt,
  isCachedChatPageFresh,
  peekCachedChatPage,
  readCachedChatMessages,
  type CachedChatPage,
} from "@/features/chat/model/messageCache";
import { addedSincePaint, mergeOpenedPage, paintCachedThread } from "@/features/chat/model/messageMerge";
import { MESSAGE_PAGE_SIZE } from "@/features/chat/model/constants";
import { reportOnce } from "@/features/chat/model/reportOnce";
import { beginOpenedPageRead, unlessSentFirst, type OpenedPageRead } from "@/features/chat/model/openedPage";
import { chatHasThreadContent, shouldProbePreviousChat } from "@/features/chat/model/draftLogic";
import { getChatMutationRevision } from "@/features/chat/drawer/drawer";
import type { useDraftChat } from "@/features/chat/hooks/useDraftChat";
import type { EditThread } from "@/features/chat/model/threadEdit";
import type { ActionFeedbackTone } from "@/ui/feedback/ActionBanner";

type Composer = ReturnType<typeof useComposerDraftApiOptional>;

type Options = {
  token: string | null;
  routeChatId: string | undefined;
  routeHighlightMessage: string | undefined;
  setHasMoreNewer: (value: boolean) => void;
  /** The route loader's view: a read that finishes after it moved on is dropped. */
  viewRef: MutableRefObject<{ version: number }>;
  draft: Pick<
    ReturnType<typeof useDraftChat>,
    "draftChatIdRef" | "skipLoadForChatIdRef" | "creatingRef" | "discardEmptyChat" | "clearDraftChat"
  >;
  messagesRef: RefObject<Message[]>;
  setChatId: Dispatch<SetStateAction<string | null>>;
  setChatLoading: Dispatch<SetStateAction<boolean>>;
  setHasMoreOlder: Dispatch<SetStateAction<boolean>>;
  editThread: EditThread;
  beginMetadataRead: () => () => boolean;
  applyMetadata: (chat: Chat | undefined) => void;
  resetMetadata: () => void;
  /** No chat on screen: the thread, its title and flags, as New chat leaves them. */
  clearView: () => void;
  notePageRead: (chatId: string, fetchedAt?: number) => void;
  notePageUnmerged: (chatId: string, unchanged?: Message[]) => void;
  clearPageSync: () => void;
  resetPaging: () => void;
  /** One read that waits for a new chat's title (useChatTitle). */
  awaitTitle: (token: string, chatId: string) => unknown;
  startNewChat: (opts?: { force?: boolean }) => void;
  showActionBanner: (message: string, icon?: IconName, tone?: ActionFeedbackTone) => void;
  t: (key: string) => string;
};

/** One open of the routed chat, for the steps below: each set is guarded by `isCurrent`, and its
 * reads carry `signal`, aborted when the view moves on (a chat switched past stops its read). */
type Open = { options: Options; chatId: string; token: string; isCurrent: () => boolean; signal: AbortSignal };

/**
 * Opens the chat the route names, once per route and account: the chat this view just made
 * as it is, a page kept moments ago at once, any other from the cached page and then the
 * server's. A Library hit no fresh kept page shows reads the hit's own window over an empty
 * thread, or over this device's cached page once that is read and holds the hit; a failed read
 * falls back to the cached page. A rotated token or a recreated callback does not open it again.
 */
export function useChatRouteOpen(options: Options) {
  const openingWindow = useRef<{ id: string; cancel: () => void } | null>(null);
  const initialWindowRef = useRef<string | undefined>(undefined);
  const { token, routeChatId } = options;
  const composer = useComposerDraftApiOptional();
  const session = getSessionGeneration();
  const signedIn = Boolean(token);
  const priorRouteChatIdRef = useRef<string | null>(null);
  useEffect(() => {
    const { viewRef, draft, messagesRef } = options;
    initialWindowRef.current = undefined;
    options.resetPaging();
    options.clearPageSync();
    if (!token) {
      options.setChatLoading(false);
      return;
    }
    const openChatId = routeChatId ?? null;
    const prevOpenChatId = priorRouteChatIdRef.current;
    const hadAssistant = chatHasThreadContent(messagesRef.current);
    if (prevOpenChatId && prevOpenChatId !== openChatId
      && shouldProbePreviousChat({ chatId: prevOpenChatId, messagesHadAssistant: hadAssistant })) {
      draft.discardEmptyChat(prevOpenChatId);
    }
    if (openChatId && draft.draftChatIdRef.current) draft.clearDraftChat();
    priorRouteChatIdRef.current = openChatId;

    const metadata = new AbortController();
    const reads = new AbortController();
    let opened: OpenedPageRead | null = null;
    const version = viewRef.current.version;
    const sameChat = () => !metadata.signal.aborted && session === getSessionGeneration() && version === viewRef.current.version;
    const isCurrent = () => !reads.signal.aborted && sameChat();
    void (async () => {
      if (!openChatId) {
        options.setChatLoading(false);
        if (!draft.creatingRef.current) options.clearView();
        return;
      }
      const open: Open = { options, chatId: openChatId, token, isCurrent, signal: reads.signal };
      if (openCreatedChat(open)) return;
      const kept = peekCachedChatPage(openChatId);
      const target = options.routeHighlightMessage;
      // A kept page the server must confirm may lose the target to newer rows: the target's own window is read.
      const keptShowsTarget = keptPageOpens(openChatId, kept) && kept.messages.some((row) => row.id === target);
      const around = target && !keptShowsTarget ? target : undefined;
      if (!around && openKeptPage(open, kept)) return;
      initialWindowRef.current = around;
      options.setChatLoading(true);
      options.setHasMoreOlder(false);
      const read = beginOpenedPageRead(openChatId);
      opened = read;
      if (around) {
        openingWindow.current = {
          id: around,
          cancel: () => {
            // A cached hit still has an unverified tail. Do not replace the
            // chosen hit now, but reconcile after the next turn changes it.
            options.notePageUnmerged(openChatId, read.hasSend() ? undefined : messagesRef.current);
            reads.abort();
            // Still in this thread. The superseded page is finished, so let
            // its held send proceed instead of stashing it in the open draft.
            read.release();
            options.setChatLoading(false);
          },
        };
      }
      await readOpenedChat(open, read, kept, composer, { signal: metadata.signal, sameChat }, around);
      if (isCurrent()) openingWindow.current = null;
    })();
    return () => {
      openingWindow.current = null;
      metadata.abort();
      reads.abort();
      // Left before the page landed: a turn waiting for it goes back to this chat's composer (not past sign-out).
      opened?.cancel(session === getSessionGeneration() ? composer : null);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reload for a new route chat or account, not a rotated token or a recreated callback
  }, [signedIn, session, routeChatId]);
  // A second Library selection can use a painted row without starting a
  // paging request. The opening window still belongs to the previous hit.
  const target = options.routeHighlightMessage;
  useEffect(() => {
    const window = openingWindow.current;
    if (target && window && target !== window.id) {
      openingWindow.current = null;
      window.cancel();
    }
  }, [target]);
  return initialWindowRef;
}

/** Paints a cached page (none: an empty thread) under the chat's drawer row, if it has one. */
function showCachedPage(
  { options, chatId }: Open,
  cached: CachedChatPage | null,
  listed = getCachedChat(chatId),
): void {
  options.setChatId(chatId);
  options.editThread((prev) => paintCachedThread(prev, cached?.messages ?? []), "cached_paint");
  options.resetMetadata();
  // The drawer row's title shows at once, a Library hit's empty thread included (review of #3163).
  if (listed) options.applyMetadata(listed);
  if (cached) options.setHasMoreOlder(cached.has_more);
}

/** The chat this view just made: it holds what it shows, so it opens without a read. True when it was. */
function openCreatedChat({ options, chatId }: Open): boolean {
  const { skipLoadForChatIdRef } = options.draft;
  if (skipLoadForChatIdRef.current !== chatId) return false;
  skipLoadForChatIdRef.current = null;
  options.setChatId(chatId);
  options.setChatLoading(false);
  // The chat this view just created holds nothing but what it shows.
  options.notePageRead(chatId);
  return true;
}

/** This device kept the page moments ago and the chat's row says nothing moved: it opens without a read. */
function keptPageOpens(chatId: string, kept: CachedChatPage | null): kept is CachedChatPage {
  const listed = getFetchedChat(chatId);
  return Boolean(kept && listed && isCachedChatPageFresh(chatId, listed.updated_at));
}

/** A page this device kept moments ago, shown without a read while its row says nothing moved. */
function openKeptPage(open: Open, kept: CachedChatPage | null): boolean {
  const { options, chatId, token } = open;
  const listed = getFetchedChat(chatId);
  if (!keptPageOpens(chatId, kept) || !listed) return false;
  // This device wrote the page moments ago and nothing suggests the chat moved on.
  showCachedPage(open, kept, listed);
  options.notePageRead(chatId, cachedChatPageFetchedAt(kept) ?? Date.now());
  options.setChatLoading(false);
  if (!listed.title && kept.messages.length > 0) options.awaitTitle(token, chatId);
  return true;
}

/** A Library destination goes directly to its window. A replaced anchor falls back
 * to the latest page. The highlight effect handles later jumps within this chat. */
async function openingPage({ token, chatId, signal }: Open, around?: string) {
  const opts = { limit: MESSAGE_PAGE_SIZE, signal };
  if (around) {
    try {
      const window = await api.listMessages(token, chatId, { ...opts, around });
      if (window.messages.some((row) => row.id === around)) return window;
    } catch (error) {
      if (!isStaleAnchor(error)) throw error;
    }
  }
  return api.listMessages(token, chatId, opts);
}

/** Start all reads together. The old thread goes at the first paint; a late disk result never
 * replaces server messages or an optimistic send (a Library hit's cached copy paints only
 * before its window lands). */
async function readOpenedChat(
  open: Open, read: OpenedPageRead, kept: CachedChatPage | null, composer: Composer,
  metadata: { signal: AbortSignal; sameChat: () => boolean }, around?: string,
): Promise<void> {
  const { options, chatId, token, isCurrent, signal } = open;
  const revision = getChatMutationRevision(chatId);
  const latestMetadata = options.beginMetadataRead();
  const painted = new Set<string>();
  let shown = false;
  let landed = false;
  let chat = getFetchedChat(chatId);
  let hasMessages = false;
  const applyRow = () => {
    if (!metadata.sameChat() || !latestMetadata() || !shown || chat?.id !== chatId) return;
    const row = revision === getChatMutationRevision(chatId) ? chat : getCachedChat(chatId);
    options.applyMetadata(row);
    if (row && !row.title && hasMessages) options.awaitTitle(token, chatId);
  };
  // This device's rows on screen: the page replaces them when it lands.
  const addRows = (cached: CachedChatPage | null) => {
    cached?.messages.forEach((m) => painted.add(m.id));
    if (painted.size) read.painted();
  };
  const paint = (cached: CachedChatPage | null) => {
    if (!isCurrent() || shown) return;
    shown = true;
    showCachedPage(open, cached);
    addRows(cached);
    applyRow();
  };
  const gone = () => {
    read.chatGone(composer);
    forgetGoneChat(chatId);
    options.startNewChat({ force: true });
  };
  const reportLoad = reportOnce("chat_load");
  if (!chat) {
    void api.getChat(token, chatId, { signal: metadata.signal }).then((row) => {
      chat = row;
      applyRow();
    }).catch((error) => {
      if (!metadata.sameChat() || !latestMetadata()) return;
      if (isGone(error)) gone();
      else reportLoad(error);
    });
  }
  // No tail on the way to an older window: only this device's copy holding the hit (review of #3163).
  const cache = () => kept ? Promise.resolve(kept) : readCachedChatMessages(chatId);
  if (around) {
    paint(null);
    void cache().then((cached) => {
      if (!isCurrent() || landed || !cached?.messages.some((row) => row.id === around)) return;
      options.editThread((prev) => paintCachedThread(prev, cached.messages), "cached_paint");
      options.setHasMoreOlder(cached.has_more);
      addRows(cached);
    });
  }
  const disk = around ? null : cache();
  if (disk) void disk.then(paint);
  try {
    const page = await unlessSentFirst(read, signal, (stop) => openingPage({ ...open, signal: stop }, around));
    landed = true;
    if (!isCurrent()) return;
    if (!page) return options.notePageUnmerged(chatId);
    paint(null);
    // A connected send may now be in this response. Preserve the active rows
    // and let the settled refresh match the server copies by client_message_id.
    const sent = addedSincePaint(options.messagesRef.current, page.messages, painted);
    // A turn sent over a Library hit goes after the newest row, never a window short of it (review of #3163).
    const short = Boolean(around && page.has_more_after && sent);
    if (!short && (read.release() || !sent)) {
      options.editThread((prev) => mergeOpenedPage(prev, page.messages, painted), "opened_page");
      options.setHasMoreOlder(page.has_more);
      options.setHasMoreNewer(page.has_more_after === true);
      options.notePageRead(chatId);
    } else options.notePageUnmerged(chatId);
    hasMessages = page.messages.length > 0;
    applyRow();
  } catch (error) {
    landed = true;
    if (!isCurrent()) return;
    if (isGone(error)) return gone();
    reportLoad(error);
    let unchanged = options.messagesRef.current;
    const sent = read.hasSend() || addedSincePaint(unchanged, [], painted);
    if (around) {
      const fallback = await cache();
      // Under what was sent meanwhile, and this device's latest row (review of #3163).
      if (isCurrent() && fallback) {
        if (!unchanged.length && !painted.size) unchanged = fallback.messages;
        options.editThread((prev) => !prev.length && !painted.size
          ? fallback.messages : mergeOpenedPage(prev, fallback.messages, painted), "cached_paint");
        options.setHasMoreOlder(fallback.has_more); applyRow();
      }
    } else if (!shown && disk) paint(await disk);
    // Keep a cached page still until a send changes it, whether that send
    // began before the failed read or only after the fallback was painted.
    if (isCurrent() && (sent || unchanged.length)) options.notePageUnmerged(chatId, sent ? undefined : unchanged);
    if (isCurrent()) sayUnlessOffline(error, () => {
      if (isCurrent()) options.showActionBanner(options.t("chat.load_failed"), "alert-circle", "error");
    });
  } finally {
    if (isCurrent()) {
      read.release();
      options.setChatLoading(false);
    }
  }
}
