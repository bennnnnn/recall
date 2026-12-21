import {
  useCallback,
  useEffect,
  useMemo,
  useLayoutEffect,
  useRef,
  useState,
  type Dispatch,
  type MutableRefObject,
  type SetStateAction,
} from "react";

import type { IconName } from "@/ui/icons/names";
import { api, type Message } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { getSessionGeneration } from "@/lib/auth/session";
import { reportFailure } from "@/lib/sentry";
import { useLatestRef } from "@/lib/latestRef";
import { isServerId } from "@/lib/serverId";
import { sayUnlessOffline } from "@/lib/network/connectionLine";
import { MESSAGE_PAGE_SIZE } from "@/features/chat/model/constants";
import { boundedWindow, unsettledKey, WINDOW_SIZE } from "@/features/chat/model/historyWindow";
import { writeCachedChatMessages } from "@/features/chat/model/messageCache";
import { mergeLocalAttachmentUris } from "@/features/chat/model/messageMerge";
import type { EditThread } from "@/features/chat/model/threadEdit";
import { forgetChatIfGone } from "@/features/chat/model/chatGone";
import type { ActionFeedbackTone } from "@/ui/feedback/ActionBanner";

type Options = {
  token: string | null;
  chatId: string | null;
  chatLoading: boolean;
  messages: Message[];
  editThread: EditThread;
  hasMoreOlder: boolean;
  setHasMoreOlder: Dispatch<SetStateAction<boolean>>;
  /** The route loader's view: a read that finishes after it moved on is dropped. */
  viewRef: MutableRefObject<{ version: number }>;
  activeChatRef: MutableRefObject<string | null>;
  showActionBanner: (message: string, icon?: IconName, tone?: ActionFeedbackTone) => void;
  t: (key: string) => string;
};

/** What a failed read says: an older or a newer page its own line, the newest page or the
 * window a chat opens on "Couldn't load this chat". */
type PageFailureKey = "chat.load_older_failed" | "chat.load_newer_failed" | "chat.load_failed";

/** A page that could not be read: Sentry hears of it, and the view that asked, still open (after
 * the connection check too), says so, unless it got no answer with the connection down (the
 * chat's offline card says that, `useOfflineRetry`). */
function pageReadFailed(
  error: unknown, read: Pick<LatestRead, "isCurrent" | "inView">, { showActionBanner, t }: Pick<Options, "showActionBanner" | "t">,
  chatId: string, failureKey: PageFailureKey,
) {
  // Deleted on another device: it goes, and the screen gives way to New chat.
  const shown = read.isCurrent();
  if (shown && forgetChatIfGone(chatId, error)) return;
  reportFailure("chat_page", error);
  // A page the reader asked for where they are: the offline card does not pull them away.
  if (shown) sayUnlessOffline(error, () => { if (read.inView()) showActionBanner(t(failureKey), "alert-circle", "error"); }, { inPlace: true });
}

/** The API's 422 for a page anchored on a message the chat no longer holds (a regenerate
 * replaced that reply): the thread on screen is stale, so the newest page is read again. */
const INVALID_CURSOR_CODE = "invalid_cursor";

function isStaleAnchor(error: unknown): boolean {
  return error instanceof ApiRequestError && error.code === INVALID_CURSOR_CODE;
}

/** A failed older or newer page: true when its anchor is gone (the caller reads the newest
 * page); otherwise reported as any failed read. */
function anchorGone(
  error: unknown, read: Pick<LatestRead, "isCurrent" | "inView">, banner: Pick<Options, "showActionBanner" | "t">,
  chatId: string, failureKey: PageFailureKey,
): boolean {
  if (isStaleAnchor(error) && read.isCurrent()) return true;
  pageReadFailed(error, read, banner, chatId, failureKey);
  return false;
}

type LatestRead = { token: string; chatId: string; isCurrent: () => boolean; inView: () => boolean };
type PageRequest = LatestRead & { jump?: Promise<void> };
type LatestDeps = Pick<Options, "editThread" | "setHasMoreOlder" | "showActionBanner" | "t"> & {
  setHasMoreNewer: (value: boolean) => void;
  requestRef: MutableRefObject<PageRequest | null>;
};

/** Read the newest page into the thread (a window going back to the end of it). */
async function readLatestPage(read: LatestRead, deps: LatestDeps): Promise<void> {
  try {
    const page = await api.listMessages(read.token, read.chatId, { limit: MESSAGE_PAGE_SIZE });
    if (!read.isCurrent()) return;
    deps.editThread((prev) => mergeLocalAttachmentUris(prev, page.messages), "latest_page");
    deps.setHasMoreOlder(page.has_more);
    deps.setHasMoreNewer(false);
    void writeCachedChatMessages(read.chatId, page.messages, page.has_more);
  } catch (error) {
    pageReadFailed(error, read, deps, read.chatId, "chat.load_failed");
  } finally {
    if (read.isCurrent()) deps.requestRef.current = null;
  }
}

function usePageRequests(
  { token, chatId, activeChatRef, viewRef, editThread, setHasMoreOlder, showActionBanner, t }:
    Pick<Options, "token" | "chatId" | "activeChatRef" | "viewRef" | "editThread" | "setHasMoreOlder" | "showActionBanner" | "t">,
  setLoadingOlder: (value: boolean) => void,
  setLoadingNewer: (value: boolean) => void,
  setHasMoreNewer: (value: boolean) => void,
) {
  const requestRef = useRef<PageRequest | null>(null);
  const session = getSessionGeneration();
  const begin = useCallback((jump = false) => {
    if (!token || !chatId || session !== getSessionGeneration() || chatId !== activeChatRef.current) return null;
    const active = requestRef.current;
    if (active?.isCurrent()) {
      if (!jump) return null;
      if (active.jump) return active;
    }
    if (jump) {
      setLoadingOlder(false);
      setLoadingNewer(false);
    }
    const version = viewRef.current.version;
    const inView = () => session === getSessionGeneration() && version === viewRef.current.version && chatId === activeChatRef.current;
    const request: PageRequest = { token, chatId, inView, isCurrent: () => inView() && requestRef.current === request };
    requestRef.current = request;
    return request;
  }, [token, chatId, session, activeChatRef, viewRef, setLoadingOlder, setLoadingNewer]);

  // Send and the scroll button share a single jump, superseding only ordinary paging.
  const jumpToLatest = useCallback((): Promise<void> => {
    const read = begin(true);
    if (!read) return Promise.resolve();
    read.jump ??= readLatestPage(read, { editThread, setHasMoreOlder, setHasMoreNewer, showActionBanner, t, requestRef });
    return read.jump;
  }, [begin, editThread, setHasMoreOlder, setHasMoreNewer, showActionBanner, t]);
  return { requestRef, begin, jumpToLatest };
}

/** Both edges matter. An earlier page must never evict a new turn that
 * arrived after the read began, even when its head cursor still matches. */
function sameEdges(before: Message[], after: Message[]) {
  return before[0]?.id === after[0]?.id && before.at(-1)?.id === after.at(-1)?.id;
}

function useBoundLiveEnd({ chatLoading, hasMoreNewer, messages, editThread, setHasMoreOlder }:
  Pick<Options, "chatLoading" | "messages" | "editThread" | "setHasMoreOlder"> & { hasMoreNewer: boolean }) {
  // New turns and foreground refreshes can grow the live end without paging.
  useLayoutEffect(() => {
    if (chatLoading || hasMoreNewer || messages.length <= WINDOW_SIZE) return;
    const window = boundedWindow(messages, false);
    if (window === messages) return;
    editThread((prev) => prev === messages ? window : prev, "newer_page");
    setHasMoreOlder(true);
  }, [chatLoading, hasMoreNewer, messages, editThread, setHasMoreOlder]);
}

/**
 * The longest an older page waits for the thread to settle. A row that is still unsettled by
 * then is one that stays so (a send that failed offline, a stopped reply the server never
 * confirms): the page is read, and later ones for the same rows go at once.
 */
export const HELD_PAGE_WAIT_MS = 12_000;

/**
 * One rule for an older page at a full window (perf audit 2026-12-20; review of #3166): the
 * thread can't be trimmed past a row the server doesn't hold yet (a reply streaming, a stopped
 * one waiting for its `done`, a picture being made, a sent message), so a page read then grows
 * it 40 rows, and a page read just before the row settles is trimmed away again. The page
 * waits, loading, until the thread is settled and trimmed, then is read once. Rows still
 * unsettled after `HELD_PAGE_WAIT_MS` are released: the page is read as before, never a dead
 * button. Another view or a window around a hit drops the wait: its page was asked for above
 * rows no longer shown.
 */
function useOlderHold(setLoadingOlder: (loading: boolean) => void) {
  const [held, setHeld] = useState(false);
  const [expired, setExpired] = useState(false);
  const released = useRef("");
  useEffect(() => {
    if (!held) return;
    const timer = setTimeout(() => setExpired(true), HELD_PAGE_WAIT_MS);
    return () => clearTimeout(timer);
  }, [held]);
  const hold = useCallback(() => {
    setHeld(true);
    setExpired(false);
    setLoadingOlder(true);
  }, [setLoadingOlder]);
  const drop = useCallback(() => {
    setHeld(false);
    setExpired(false);
    setLoadingOlder(false);
  }, [setLoadingOlder]);
  /** Whether an older page read now must wait: the window is full and holds rows not yet released. */
  const mustWait = useCallback((messages: Message[]) => {
    const unsettled = messages.length >= WINDOW_SIZE ? unsettledKey(messages) : "";
    return unsettled !== "" && unsettled !== released.current;
  }, []);
  const release = useCallback((messages: Message[]) => {
    released.current = unsettledKey(messages);
  }, []);
  return { held, expired, hold, drop, mustWait, release };
}

type OlderHold = ReturnType<typeof useOlderHold>;

/** Reads the held page once the thread is settled and trimmed, or once its wait is over. */
function useResumeHeldOlder({ hold, messages, trimPending, loadOlder }: {
  hold: OlderHold; messages: Message[]; trimPending: boolean; loadOlder: () => Promise<void>;
}) {
  const { held, expired, drop, release } = hold;
  useEffect(() => {
    if (!held) return;
    const settled = unsettledKey(messages) === "";
    if (settled ? trimPending : !expired) return;
    if (!settled) release(messages);
    drop();
    void loadOlder();
  }, [held, expired, drop, release, messages, trimPending, loadOlder]);
}

/** Whether `useBoundLiveEnd` is about to trim the thread: the same test it makes. */
function liveEndTrimPending(chatLoading: boolean, hasMoreNewer: boolean, messages: Message[]): boolean {
  return !chatLoading && !hasMoreNewer && messages.length > WINDOW_SIZE && boundedWindow(messages, false) !== messages;
}

/**
 * Paging within the open chat: older pages above the thread and, after a jump to a
 * highlighted message deep in it, a window around it with newer pages below until the
 * window meets the newest message. One a thousand messages back was reached 40
 * messages at a time, 25 requests in a row (code-health audit NET-18). A send from
 * a window first goes back to the newest page (`jumpToLatest`).
 */
export function useChatPaging({
  token, chatId, chatLoading, messages, editThread, hasMoreOlder, setHasMoreOlder,
  viewRef, activeChatRef, showActionBanner, t,
}: Options) {
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [loadingNewer, setLoadingNewer] = useState(false);
  const [hasMoreNewer, setHasMoreNewer] = useState(false);
  const olderHold = useOlderHold(setLoadingOlder);
  const { hold: holdOlder, drop: dropHeldOlder, mustWait } = olderHold;
  const latest = useLatestRef(messages);

  useBoundLiveEnd({ chatLoading, hasMoreNewer, messages, editThread, setHasMoreOlder });

  const { requestRef, begin, jumpToLatest } = usePageRequests(
    { token, chatId, activeChatRef, viewRef, editThread, setHasMoreOlder, showActionBanner, t },
    setLoadingOlder, setLoadingNewer, setHasMoreNewer,
  );

  const loadPage = useCallback(async (older: boolean) => {
    const anchor = older ? messages[0] : messages.at(-1);
    if (chatLoading || !(older ? hasMoreOlder : hasMoreNewer) || !anchor || !isServerId(anchor.id)) return;
    if (older && mustWait(messages)) return holdOlder();
    const read = begin();
    if (!read) return;
    const setLoading = older ? setLoadingOlder : setLoadingNewer;
    setLoading(true);
    let stale = false;
    try {
      const cursor = older ? { before: anchor.id } : { after: anchor.id };
      const page = await api.listMessages(read.token, read.chatId, { limit: MESSAGE_PAGE_SIZE, ...cursor });
      const rows = latest.current;
      if (!read.isCurrent() || !sameEdges(messages, rows)) return;
      const known = new Set(rows.map((row) => row.id));
      const fresh = page.messages.filter((row) => !known.has(row.id));
      const joined = older ? [...fresh, ...rows] : [...rows, ...fresh];
      const window = boundedWindow(joined, older);
      editThread((prev) => read.inView() && prev === rows ? window : prev, older ? "older_page" : "newer_page");
      if (older) setHasMoreOlder(page.has_more);
      else setHasMoreNewer(page.has_more_after === true);
      if (window !== joined) (older ? setHasMoreNewer : setHasMoreOlder)(true);
    } catch (error) {
      stale = sameEdges(messages, latest.current) && anchorGone(error, read, { showActionBanner, t }, read.chatId,
        older ? "chat.load_older_failed" : "chat.load_newer_failed");
    } finally {
      if (read.isCurrent()) {
        requestRef.current = null;
        setLoading(false);
      }
    }
    if (stale) await jumpToLatest();
  }, [begin, requestRef, chatLoading, mustWait, holdOlder, hasMoreOlder, hasMoreNewer, messages, latest, editThread, setHasMoreOlder, showActionBanner, t, jumpToLatest]);
  const loadOlderMessages = useCallback(() => loadPage(true), [loadPage]);
  const loadNewerMessages = useCallback(() => loadPage(false), [loadPage]);
  useResumeHeldOlder({ hold: olderHold, messages, loadOlder: loadOlderMessages,
    trimPending: liveEndTrimPending(chatLoading, hasMoreNewer, messages) });

  /** Show the window around `messageId`; false when it could not be read. */
  const openAround = useCallback(async (messageId: string): Promise<boolean> => {
    const read = begin();
    if (!read) return false;
    dropHeldOlder();
    try {
      const page = await api.listMessages(read.token, read.chatId, { limit: MESSAGE_PAGE_SIZE, around: messageId });
      if (!read.isCurrent() || page.messages.length === 0) return false;
      editThread(page.messages, "window_around");
      setHasMoreOlder(page.has_more);
      setHasMoreNewer(page.has_more_after === true);
      return true;
    } catch (error) {
      // A hit whose message is gone: the caller opens the chat as it would without one.
      if (!isStaleAnchor(error)) pageReadFailed(error, read, { showActionBanner, t }, read.chatId, "chat.load_failed");
      return false;
    } finally {
      if (read.isCurrent()) requestRef.current = null;
    }
  }, [begin, requestRef, dropHeldOlder, editThread, setHasMoreOlder, showActionBanner, t]);

  /** A new view (another chat, New chat): nothing in flight belongs to it. */
  const resetPaging = useCallback(() => {
    requestRef.current = null;
    dropHeldOlder();
    setLoadingNewer(false);
    setHasMoreNewer(false);
  }, [requestRef, dropHeldOlder]);

  /** The thread ends before the newest message (a window): its "Load newer" page. */
  const newerPage = useMemo(
    () => (hasMoreNewer ? { loading: loadingNewer, load: loadNewerMessages } : null),
    [hasMoreNewer, loadingNewer, loadNewerMessages],
  );

  return {
    loadingOlder, loadOlderMessages,
    hasMoreNewer, newerPage,
    openAround, jumpToLatest, resetPaging,
  };
}
