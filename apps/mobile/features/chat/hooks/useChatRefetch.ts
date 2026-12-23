import { useCallback, useEffect, useLayoutEffect, useRef, type Dispatch, type MutableRefObject, type RefObject, type SetStateAction } from "react";
import type { AppStateStatus } from "react-native";

import { api, type Chat, type Message } from "@/lib/api";
import { getSessionGeneration } from "@/lib/auth/session";
import { reportOnce } from "@/features/chat/model/reportOnce";
import { onAppStateChange } from "@/lib/foregroundRefresh";
import { getCachedChat, getFetchedChat } from "@/features/chat/model/chatListCache";
import { forgetChatIfGone } from "@/features/chat/model/chatGone";
import { shouldForceForegroundChatRecovery, shouldRefetchChatOnForeground } from "@/features/chat/model/foregroundRefetch";
import { markCachedChatPagesStale, shouldSkipChatPageRead } from "@/features/chat/model/messageCache";
import { refreshThread } from "@/features/chat/model/messageMerge";
import { MESSAGE_PAGE_SIZE } from "@/features/chat/model/constants";
import { getChatMutationRevision } from "@/features/chat/drawer/drawer";
import type { EditThread } from "@/features/chat/model/threadEdit";

/** `silentRefetchChat`: the open chat's newest page, merged into the thread without a spinner.
 * `signal`: the caller's view, which stops the read when it moves on. */
type Refetch = (
  openChatId: string,
  cancelled: () => boolean,
  opts?: { force?: boolean; signal?: AbortSignal },
) => Promise<void>;

type RefetchOptions = {
  routeHighlightMessage?: string;
  token: string | null;
  /** The route loader's view: a read that finishes after it moved on is dropped. */
  viewRef: MutableRefObject<{ version: number }>;
  activeChatRef: RefObject<string | null>;
  messagesRef: RefObject<Message[]>;
  setChatId: Dispatch<SetStateAction<string | null>>;
  editThread: EditThread;
  setHasMoreOlder: Dispatch<SetStateAction<boolean>>;
  beginMetadataRead: () => () => boolean;
  applyMetadata: (chat: Chat | undefined) => void;
  notePageRead: (chatId: string) => void;
  /** A reply streams or a picture is being made: its own end brings the page. */
  turnBusy: () => boolean;
  /** The thread is a window around a highlighted message, not the newest page. */
  hasMoreNewer: boolean;
};

type Page = { messages: Message[]; has_more: boolean };

/** Fill small gaps opened by another device. Beyond three extra reads, show
 * a continuous, pageable recent window instead of splicing across a hole. */
async function bridgeHistory(previous: Message[], newest: Page, stale: () => boolean, older: (before: string) => Promise<Page>) {
  const shown = new Set(previous.map((row) => row.id));
  let page = newest;
  for (let i = 0; i < 3 && !stale() && shown.size && page.has_more && page.messages.length; i++) {
    if (page.messages.some((row) => shown.has(row.id))) break;
    const before = page.messages[0].id;
    const prior = await older(before);
    if (!prior.messages.length || prior.messages.some((row) => row.id === before)) break;
    page = { messages: [...prior.messages, ...page.messages], has_more: prior.has_more };
  }
  const loaded = new Set(page.messages.map((row) => row.id));
  const retainedPrefix = page.has_more && previous.findIndex((row) => loaded.has(row.id)) > 0;
  return { ...page, retainedPrefix };
}

/**
 * Reads the open chat's newest page and merges it into the thread, unless it was read within
 * the stale window (`force` reads it anyway). The thread on screen stays as it is when the
 * read fails, or when anything changed it while the read was out; a chat the read finds gone
 * goes (`forgetChatIfGone`).
 */
export function useSilentRefetchChat({
  token, viewRef, activeChatRef, messagesRef, setChatId, editThread, setHasMoreOlder, applyMetadata, notePageRead,
  turnBusy, hasMoreNewer, beginMetadataRead, routeHighlightMessage,
}: RefetchOptions): Refetch {
  const session = getSessionGeneration();
  // A local Library hit may scroll without a network request or a view change.
  // Keep its selection revision after the transient route parameter clears.
  const selection = useRef(0);
  useLayoutEffect(() => {
    if (routeHighlightMessage) ++selection.current;
  }, [routeHighlightMessage]);
  // Page reconciliation ends as soon as its rows land. The independent metadata
  // request stays valid until a newer read, a view change or unmount.
  useEffect(() => () => { beginMetadataRead(); }, [beginMetadataRead]);
  const inFlight = useRef<{ id: string; version: number; rows: Message[]; stale: () => boolean } | null>(null);
  return useCallback(
    async (openChatId, cancelled, opts) => {
      if (!token || session !== getSessionGeneration() || openChatId !== activeChatRef.current || hasMoreNewer) return;
      const version = viewRef.current.version;
      const ownerSession = getSessionGeneration();
      const previousMessages = messagesRef.current;
      const startedAtSelection = selection.current;
      const stale = () =>
        cancelled() || opts?.signal?.aborted === true || ownerSession !== getSessionGeneration() || version !== viewRef.current.version ||
        selection.current !== startedAtSelection || turnBusy() || messagesRef.current !== previousMessages;
      if (await shouldSkipChatPageRead(openChatId, opts?.force)) return;
      if (stale()) return;
      const running = inFlight.current;
      if (running?.id === openChatId && running.version === version && running.rows === previousMessages && !running.stale()) return;
      const read = { id: openChatId, version, rows: previousMessages, stale };
      inFlight.current = read;
      const report = reportOnce("chat_refresh");
      try {
        const revision = getChatMutationRevision(openChatId);
        const latestMetadata = beginMetadataRead();
        const currentRow = () => latestMetadata() && !opts?.signal?.aborted &&
          ownerSession === getSessionGeneration() && viewRef.current.version === version && activeChatRef.current === openChatId;
        // Recovery of an early send must not wait for an unrelated title read.
        const row = getFetchedChat(openChatId);
        if (row) applyMetadata(row);
        else void api.getChat(token, openChatId, { signal: opts?.signal }).then((chat) => {
          if (currentRow() && chat.id === openChatId) {
            applyMetadata(revision === getChatMutationRevision(openChatId) ? chat : getCachedChat(openChatId));
          }
        }).catch((error) => {
          if (currentRow() && !forgetChatIfGone(openChatId, error)) report(error);
        });
        const newest = await api.listMessages(token, openChatId, { limit: MESSAGE_PAGE_SIZE, signal: opts?.signal });
        if (stale()) return;
        const page = await bridgeHistory(previousMessages, newest, stale, (before) =>
          api.listMessages(token, openChatId, { limit: MESSAGE_PAGE_SIZE, before, signal: opts?.signal }));
        if (stale()) return;
        setChatId(openChatId);
        editThread((prev) => refreshThread(prev, page.messages, page.retainedPrefix), "page_refresh");
        if (!page.retainedPrefix) setHasMoreOlder(page.has_more);
        notePageRead(openChatId);
      } catch (error) {
        // Deleted on another device: it goes, and the screen gives way to New chat.
        if (cancelled() || ownerSession !== getSessionGeneration()) return;
        if (!forgetChatIfGone(openChatId, error)) report(error); // The messages on screen stay.
      } finally {
        if (inFlight.current === read) inFlight.current = null;
      }
    },
    [
      token, session, viewRef, activeChatRef, messagesRef, setChatId, editThread, setHasMoreOlder, applyMetadata,
      notePageRead, turnBusy, hasMoreNewer, beginMetadataRead,
    ],
  );
}

type ForegroundOptions = {
  token: string | null;
  chatId: string | null;
  routeChatId: string | undefined;
  // AppState closures must read the latest flags: deps alone would leave a stale "still
  // streaming" view after ws.onclose commits a partial reply.
  streamingRef: RefObject<boolean>;
  chatLoadingRef: RefObject<boolean>;
  imageGeneratingRef: RefObject<boolean>;
  refetch: Refetch;
};

/**
 * A return from the background reads the open chat again: another device may have written to
 * it, and a reply cut off when the app left is read past the stale window. The listener
 * follows the chat and the account; a new message never subscribes it again.
 */
export function useForegroundRefetch({
  token, chatId, routeChatId, streamingRef, chatLoadingRef, imageGeneratingRef, refetch,
}: ForegroundOptions): void {
  const session = getSessionGeneration();
  const wasStreamingWhenBackgroundedRef = useRef(false);
  const deferred = useRef<string | null>(null);
  useEffect(() => {
    const id = deferred.current;
    if (!id || id !== (routeChatId ?? chatId) || streamingRef.current || chatLoadingRef.current || imageGeneratingRef.current) return;
    deferred.current = null;
    wasStreamingWhenBackgroundedRef.current = false;
    void refetch(id, () => session !== getSessionGeneration(), { force: true });
  });
  useEffect(() => {
    let cancelled = false;
    // The chat or account moving on stops a read still out for the last one.
    const reads = new AbortController();
    const onAppState = (state: AppStateStatus, returned: boolean) => {
      if (session !== getSessionGeneration()) return;
      if (state === "background" || state === "inactive") {
        // Another device may write to any chat while this one is away.
        deferred.current = null;
        if (state === "background") markCachedChatPagesStale();
        if (streamingRef.current || imageGeneratingRef.current) {
          wasStreamingWhenBackgroundedRef.current = true;
        }
        // An unused draft is dropped by useDraftChat, once, on background.
        return;
      }
      // An iOS "inactive" blip (Control Centre, a prompt) left the socket and the page as they were.
      if (!returned) return;
      // Backgrounding mid-stream kills the socket; onclose commits a truncated
      // bubble. When we return to foreground with streaming finished, pull the
      // server's full reply without requiring the user to leave the chat.
      const openChatId = routeChatId ?? chatId;
      if (openChatId && token && (streamingRef.current || imageGeneratingRef.current || chatLoadingRef.current)) {
        deferred.current = openChatId;
        return;
      }
      if (
        !openChatId ||
        !shouldRefetchChatOnForeground({
          appState: state,
          token,
          chatId: openChatId,
          streaming: streamingRef.current,
          chatLoading: chatLoadingRef.current,
          imageGenerating: imageGeneratingRef.current,
        })
      ) {
        return;
      }
      const force = shouldForceForegroundChatRecovery({
        wasStreamingWhenBackgrounded: wasStreamingWhenBackgroundedRef.current,
      });
      wasStreamingWhenBackgroundedRef.current = false;
      void refetch(openChatId, () => cancelled, { force, signal: reads.signal });
    };
    const stopAppState = onAppStateChange(onAppState);
    return () => {
      deferred.current = null;
      cancelled = true;
      reads.abort();
      stopAppState();
    };
  }, [chatId, routeChatId, token, refetch, session, imageGeneratingRef, chatLoadingRef, streamingRef]);
}
