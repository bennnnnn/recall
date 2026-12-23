import { useCallback, useEffect, useRef, type Dispatch, type MutableRefObject, type RefObject, type SetStateAction } from "react";
import type { AppStateStatus } from "react-native";

import { api, type Chat, type Message } from "@/lib/api";
import { isAbortError } from "@/lib/api/abort";
import { ApiRequestError } from "@/lib/api/errorBody";
import { getSessionGeneration } from "@/lib/auth/session";
import { useLatestRef } from "@/lib/latestRef";
import { reportFailure } from "@/lib/sentry";
import { onAppStateChange } from "@/lib/foregroundRefresh";
import { getCachedChat, getFetchedChat } from "@/features/chat/model/chatListCache";
import { forgetChatIfGone } from "@/features/chat/model/chatGone";
import { shouldForceForegroundChatRecovery, shouldRefetchChatOnForeground } from "@/features/chat/model/foregroundRefetch";
import { markCachedChatPagesStale, shouldSkipChatPageRead } from "@/features/chat/model/messageCache";
import { schedulePageRead } from "@/features/chat/model/schedulePageRead";
import { refreshThread } from "@/features/chat/model/messageMerge";
import { MESSAGE_PAGE_SIZE } from "@/features/chat/model/constants";
import { getChatMutationRevision } from "@/features/chat/drawer/drawer";
import type { EditThread } from "@/features/chat/model/threadEdit";
import { readStamp, sentSinceLost, type ReadStamp } from "@/lib/network/outage";

/** `silentRefetchChat`: the open chat's newest page, merged into the thread without a spinner.
 * `signal`: the caller's view, which stops the read when it moves on. Resolves to the server's
 * Retry-After when it refused the read, so a caller that reads again waits that long first. */
type Refetch = (
  openChatId: string,
  cancelled: () => boolean,
  opts?: { force?: boolean; signal?: AbortSignal },
) => Promise<number | undefined>;

type RefetchOptions = {
  pageRevision: RefObject<number>;
  token: string | null;
  /** The route loader's view: a read that finishes after it moved on is dropped. */
  viewRef: MutableRefObject<{ version: number }>;
  activeChatRef: RefObject<string | null>;
  messagesRef: RefObject<Message[]>;
  setChatId: Dispatch<SetStateAction<string | null>>;
  editThread: EditThread;
  setHasMoreOlder: Dispatch<SetStateAction<boolean>>;
  applyMetadata: (chat: Chat | undefined) => void;
  /** The newest page landed, by a read `stamp`ed as it was sent. */
  notePageRead: (chatId: string, stamp: ReadStamp) => void;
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

/** A newest-page read out: what it was asked against, when it was sent, and its result. */
type InFlightRead = {
  id: string; version: number; rows: Message[]; stale: () => boolean;
  sent: ReadStamp; done: Promise<number | undefined> | null;
};

/**
 * Reads the open chat's newest page and merges it into the thread, unless it was read within
 * the stale window (`force` reads it anyway). The thread on screen stays as it is when the
 * read fails, or when anything changed it while the read was out; a chat the read finds gone
 * goes (`forgetChatIfGone`).
 */
export function useSilentRefetchChat({
  token, pageRevision, viewRef, activeChatRef, messagesRef, setChatId, editThread, setHasMoreOlder, applyMetadata, notePageRead,
  turnBusy, hasMoreNewer,
}: RefetchOptions): Refetch {
  const session = getSessionGeneration();
  // Reconnect and foreground reads share the same server deadline.
  const cooldowns = useRef(new Map<string, number>());
  const inFlight = useRef<InFlightRead | null>(null);
  return useCallback(
    async (openChatId, cancelled, opts) => {
      if (!token || session !== getSessionGeneration() || openChatId !== activeChatRef.current || hasMoreNewer) return;
      const version = viewRef.current.version;
      const ownerSession = getSessionGeneration();
      const previousMessages = messagesRef.current;
      const page = pageRevision.current;
      const stale = () =>
        cancelled() || opts?.signal?.aborted === true || ownerSession !== getSessionGeneration() || version !== viewRef.current.version ||
        turnBusy() || pageRevision.current !== page || messagesRef.current !== previousMessages;
      if (await shouldSkipChatPageRead(openChatId, opts?.force)) return;
      if (stale()) return;
      const key = String(session) + ":" + openChatId;
      const now = Date.now();
      for (const [id, until] of cooldowns.current) if (until <= now) cooldowns.current.delete(id);
      const until = cooldowns.current.get(key);
      if (until) return until - now;
      // The same read already out is joined, and its result awaited; one sent before the
      // connection was last lost is not the read the API's return asks for (review of #3190).
      const running = inFlight.current;
      if (running?.id === openChatId && running.version === version && running.rows === previousMessages &&
        !running.stale() && sentSinceLost(running.sent)) return running.done ?? undefined;
      const read: InFlightRead = { id: openChatId, version, rows: previousMessages, stale, sent: readStamp(), done: null };
      inFlight.current = read;
      const superseded = () => inFlight.current !== read || stale();
      read.done = (async () => {
        try {
          const revision = getChatMutationRevision(openChatId);
          const [chat, newest] = await Promise.all([
            getFetchedChat(openChatId) ?? api.getChat(token, openChatId, { signal: opts?.signal }),
            api.listMessages(token, openChatId, { limit: MESSAGE_PAGE_SIZE, signal: opts?.signal }),
          ]);
          if (superseded()) return;
          const page = await bridgeHistory(previousMessages, newest, superseded, (before) =>
            api.listMessages(token, openChatId, { limit: MESSAGE_PAGE_SIZE, before, signal: opts?.signal }));
          if (superseded()) return;
          setChatId(chat.id);
          applyMetadata(revision === getChatMutationRevision(openChatId) ? chat : getCachedChat(openChatId));
          editThread((prev) => refreshThread(prev, page.messages, page.retainedPrefix), "page_refresh");
          if (!page.retainedPrefix) setHasMoreOlder(page.has_more);
          notePageRead(openChatId, read.sent);
        } catch (error) {
          // The server's word holds however the thread moved meanwhile (review of #3190): a chat
          // deleted on another device goes (the screen gives way to New chat), and a refusal's
          // Retry-After is kept. Only a cancelled read or another sign-in hears nothing.
          if (isAbortError(error) || ownerSession !== getSessionGeneration()) return;
          if (forgetChatIfGone(openChatId, error)) return;
          reportFailure("chat_refresh", error); // The messages on screen stay.
          if (error instanceof ApiRequestError && error.retryAfterMs) {
            cooldowns.current.set(key, Date.now() + error.retryAfterMs);
            return error.retryAfterMs;
          }
        } finally {
          if (inFlight.current === read) inFlight.current = null;
        }
      })();
      return read.done;
    },
    [
      token, session, pageRevision, viewRef, activeChatRef, messagesRef, setChatId, editThread, setHasMoreOlder, applyMetadata,
      notePageRead, turnBusy, hasMoreNewer,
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
  const retry = useRef<(() => void) | null>(null);
  // A token refreshed for the same account is no move: a read owed (a Retry-After) stays owed.
  const latest = useLatestRef({ token, refetch });
  const signedIn = Boolean(token);
  // Each read is the scheduler's: a newer one, the app going away, or the chat or account moving
  // on cancels it, its request too.
  const refresh = useCallback((id: string, force: boolean) => {
    retry.current?.();
    retry.current = schedulePageRead(async (cancelled, signal) => {
      if (session !== getSessionGeneration()) return;
      if (streamingRef.current || imageGeneratingRef.current || chatLoadingRef.current) {
        deferred.current = id;
        return;
      }
      return latest.current.refetch(id, cancelled, { force, signal });
    });
  }, [latest, session, streamingRef, imageGeneratingRef, chatLoadingRef]);
  useEffect(() => {
    const id = deferred.current;
    if (!id || id !== (routeChatId ?? chatId) || streamingRef.current || chatLoadingRef.current || imageGeneratingRef.current) return;
    deferred.current = null;
    wasStreamingWhenBackgroundedRef.current = false;
    refresh(id, true);
  });
  useEffect(() => {
    const onAppState = (state: AppStateStatus, returned: boolean) => {
      if (session !== getSessionGeneration()) return;
      if (state === "background" || state === "inactive") {
        // Another device may write to any chat while this one is away.
        deferred.current = null;
        if (state === "background") {
          // The next foreground read observes the same per-chat cooldown.
          retry.current?.();
          markCachedChatPagesStale();
        }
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
      const token = latest.current.token;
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
      refresh(openChatId, force);
    };
    const stopAppState = onAppStateChange(onAppState);
    return () => {
      deferred.current = null;
      retry.current?.(); // The chat or account moving on stops a read still out for the last one.
      stopAppState();
    };
  }, [chatId, routeChatId, signedIn, latest, refresh, session, imageGeneratingRef, chatLoadingRef, streamingRef]);
}
