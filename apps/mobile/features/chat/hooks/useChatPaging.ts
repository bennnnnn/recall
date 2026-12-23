import {
  useCallback,
  useMemo,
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
import { joinPage } from "@/features/chat/model/historyWindow";
import { readHeldRows } from "@/features/chat/model/olderPageHold";
import { useOlderHold, useOlderHoldEvents } from "@/features/chat/hooks/useOlderPageHold";
import { liveEndTrim, useBoundLiveEnd } from "@/features/chat/hooks/useBoundLiveEnd";
import { writeCachedChatMessages } from "@/features/chat/model/messageCache";
import { mergeLocalAttachmentUris } from "@/features/chat/model/messageMerge";
import type { EditThread } from "@/features/chat/model/threadEdit";
import { forgetChatIfGone } from "@/features/chat/model/chatGone";
import { pageReadStarted } from "@/features/chat/model/pageReads";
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

/** Whether rows follow a newer page. One that reached the end is the newest page, noted as a jump's is. */
function moreAfter(page: { has_more_after?: boolean | null }, noteRead: () => unknown): boolean {
  if (page.has_more_after === true) return true;
  noteRead();
  return false;
}

/** Read the newest page into the thread (a window going back to the end of it). */
async function readLatestPage(read: LatestRead, deps: LatestDeps): Promise<void> {
  try {
    const noteRead = pageReadStarted(read.chatId);
    const page = await api.listMessages(read.token, read.chatId, { limit: MESSAGE_PAGE_SIZE });
    if (!read.isCurrent()) return;
    deps.editThread((prev) => mergeLocalAttachmentUris(prev, page.messages), "latest_page");
    deps.setHasMoreOlder(page.has_more);
    deps.setHasMoreNewer(false);
    // The newest page: a reconnect read held back meanwhile has nothing left to bring.
    // Kept as of its send: a page sent before a loss is not taken for one read after it.
    const sent = noteRead();
    void writeCachedChatMessages(read.chatId, page.messages, page.has_more, new Date(sent.at).toISOString());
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

/** Lay a page's window over the rows it was read against. A content-only change (feedback, for
 * instance) queued in the same commit is kept; any other change wins and the page is dropped.
 * `applied` (its paging flags) runs only with the page: a dropped page's flags would hide the
 * rows it never added (review of #3190). */
function pageOver(rows: Message[], window: Message[], inView: () => boolean, applied: () => void) {
  return (prev: Message[]): Message[] => {
    if (!inView()) return prev;
    if (prev !== rows && (prev.length !== rows.length || prev.some((row, i) => row.id !== rows[i].id))) return prev;
    void Promise.resolve().then(applied); // After the update: never a state change inside it.
    if (prev === rows) return window;
    const live = new Map(prev.map((row) => [row.id, row]));
    return window.map((row) => live.get(row.id) ?? row);
  };
}

/** Both edges matter. An earlier page must never evict a new turn that
 * arrived after the read began, even when its head cursor still matches. */
function sameEdges(before: Message[], after: Message[]) {
  return before[0]?.id === after[0]?.id && before.at(-1)?.id === after.at(-1)?.id;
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
  const { held: heldOlder, step: stepHold, topSeen, setOlderSeen } = useOlderHold(setLoadingOlder);
  const latest = useLatestRef(messages);

  const { olderHeadRef, latestPicks, preferLatest, setSeenRows, pageWindow } = useBoundLiveEnd({
    chatLoading, hasMoreNewer, messages, editThread, setHasMoreOlder, setHasMoreNewer, heldOlder });

  const { requestRef, begin, jumpToLatest } = usePageRequests(
    { token, chatId, activeChatRef, viewRef, editThread, setHasMoreOlder, showActionBanner, t },
    setLoadingOlder, setLoadingNewer, setHasMoreNewer,
  );

  const loadPage = useCallback(async (older: boolean) => {
    const anchor = older ? messages[0] : messages.at(-1);
    if (chatLoading || !(older ? hasMoreOlder : hasMoreNewer) || !anchor || !isServerId(anchor.id)) return;
    if (older && !stepHold({ type: "tap", rows: readHeldRows(messages, false) })) return;
    const read = begin();
    if (!read) return;
    const setLoading = older ? setLoadingOlder : setLoadingNewer;
    setLoading(true);
    let stale = false;
    const picks = latestPicks.current;
    try {
      const noteRead = pageReadStarted(read.chatId);
      const page = await api.listMessages(read.token, read.chatId, {
        limit: MESSAGE_PAGE_SIZE, ...(older ? { before: anchor.id } : { after: anchor.id }) });
      const rows = latest.current;
      if (!read.isCurrent() || !sameEdges(messages, rows)) return;
      const { added, joined } = joinPage(rows, page.messages, older);
      const { window, cut } = pageWindow(picks, older, added, joined);
      const more = older ? page.has_more : moreAfter(page, noteRead);
      const flags = () => { (older ? setHasMoreOlder : setHasMoreNewer)(more); if (cut) (cut === "newer" ? setHasMoreNewer : setHasMoreOlder)(true); };
      editThread(pageOver(rows, window, read.inView, flags), older ? "older_page" : "newer_page");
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
  }, [begin, requestRef, chatLoading, stepHold, hasMoreOlder, hasMoreNewer, messages, latest, latestPicks, pageWindow, editThread, setHasMoreOlder, showActionBanner, t, jumpToLatest]);
  const loadOlderMessages = useCallback(() => loadPage(true), [loadPage]);
  const loadNewerMessages = useCallback(() => loadPage(false), [loadPage]);
  useOlderHoldEvents({ held: heldOlder, step: stepHold, loadOlder: loadOlderMessages, topSeen,
    rows: readHeldRows(messages, liveEndTrim(chatLoading, hasMoreNewer, messages) !== null) });

  /** Show the window around `messageId`; false when it could not be read. */
  const openAround = useCallback(async (messageId: string): Promise<boolean> => {
    const read = begin();
    if (!read) return false;
    stepHold({ type: "drop" });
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
  }, [begin, requestRef, stepHold, editThread, setHasMoreOlder, showActionBanner, t]);

  /** A new view (another chat, New chat): nothing in flight belongs to it. */
  const resetPaging = useCallback(() => {
    olderHeadRef.current = null;
    setSeenRows(null);
    requestRef.current = null;
    stepHold({ type: "drop" });
    setLoadingOlder(false);
    setLoadingNewer(false);
    setHasMoreNewer(false);
  }, [requestRef, stepHold, olderHeadRef, setSeenRows]);

  /** The thread ends before the newest message (a window): its "Load newer" page. */
  const newerPage = useMemo(
    () => (hasMoreNewer ? { loading: loadingNewer, load: loadNewerMessages } : null),
    [hasMoreNewer, loadingNewer, loadNewerMessages],
  );

  return {
    loadingOlder, loadOlderMessages, setOlderSeen, setSeenRows,
    hasMoreNewer, newerPage,
    openAround, jumpToLatest, preferLatest, resetPaging,
  };
}
