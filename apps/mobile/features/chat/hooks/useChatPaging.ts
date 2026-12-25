import {
  useCallback,
  useMemo,
  useRef,
  useState,
  type Dispatch,
  type MutableRefObject,
  type SetStateAction,
} from "react";

import { api, type Message } from "@/lib/api";
import { getSessionGeneration } from "@/lib/auth/session";
import { useLatestRef } from "@/lib/latestRef";
import { isServerId } from "@/lib/serverId";
import {
  anchorGone, readLatestPage, wantedNow, readWindowAround, type LatestOutcome, type PageBanner, type PageFailureKey, type PageRequest,
} from "@/features/chat/model/chatPageReads";
import { MESSAGE_PAGE_SIZE } from "@/features/chat/model/constants";
import { joinPage } from "@/features/chat/model/historyWindow";
import { readHeldRows } from "@/features/chat/model/olderPageHold";
import { useOlderHold, useOlderHoldEvents } from "@/features/chat/hooks/useOlderPageHold";
import { liveEndTrim, useBoundLiveEnd } from "@/features/chat/hooks/useBoundLiveEnd";
import type { EditThread } from "@/features/chat/model/threadEdit";

type Options = PageBanner & {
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
};

/** The thread as it is when asked: its last row, and that row only while it is a window's. */
function useThreadEnd(messages: Message[], hasMoreNewer: boolean) {
  const latest = useLatestRef(messages);
  const windowed = useLatestRef(hasMoreNewer);
  const lastId = useCallback(() => latest.current.at(-1)?.id ?? null, [latest]);
  const windowEnd = useCallback(() => (windowed.current ? lastId() : null), [windowed, lastId]);
  return { latest, lastId, windowEnd };
}

function usePageRequests(
  { token, chatId, activeChatRef, viewRef, editThread, setHasMoreOlder, showActionBanner, t }:
    Pick<Options, "token" | "chatId" | "activeChatRef" | "viewRef" | "editThread" | "setHasMoreOlder" | "showActionBanner" | "t">,
  setLoadingOlder: (value: boolean) => void,
  setLoadingNewer: (value: boolean) => void,
  setHasMoreNewer: (value: boolean) => void,
  lastId: () => string | null,
  windowEnd: () => string | null,
) {
  const requestRef = useRef<PageRequest | null>(null);
  // The old window's last row when the newest page could not be read: a turn taken since stands
  // right under it, and a page read after that turn would skip every message between them.
  const gapRef = useRef<string | null>(null);
  const session = getSessionGeneration();
  const begin = useCallback((jump = false) => {
    if (!token || !chatId || session !== getSessionGeneration() || chatId !== activeChatRef.current) return null;
    const active = requestRef.current;
    if (active?.isCurrent()) {
      if (jump && active.jump) return active;
      // A newest page no one waits for any more (a call hung up) gives way to any other read.
      if (!jump && (!active.jump || wantedNow(active))) return null;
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
  const jumpToLatest = useCallback((failureKey: PageFailureKey = "chat.load_failed", wanted: () => boolean = () => true): Promise<LatestOutcome> => {
    const read = begin(true);
    if (!read) return Promise.resolve("left");
    (read.wantedBy ??= []).push({ wanted, failureKey });
    read.jump ??= readLatestPage(read, {
      editThread, setHasMoreOlder, setHasMoreNewer, showActionBanner, t, requestRef, gapRef, windowEnd,
    });
    return read.jump;
  }, [begin, editThread, setHasMoreOlder, setHasMoreNewer, showActionBanner, t, windowEnd]);
  const dropRequests = useCallback(() => {
    requestRef.current = null;
    gapRef.current = null;
  }, []);
  const hasGap = useCallback(() => gapRef.current !== null && gapRef.current !== lastId(), [lastId]);
  return { requestRef, gapRef, hasGap, dropRequests, begin, jumpToLatest };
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
  const { latest, lastId, windowEnd } = useThreadEnd(messages, hasMoreNewer);

  const { olderHeadRef, latestPicks, preferLatest, setSeenRows, pageWindow } = useBoundLiveEnd({
    chatLoading, hasMoreNewer, messages, editThread, setHasMoreOlder, setHasMoreNewer, heldOlder });

  const { requestRef, gapRef, hasGap, dropRequests, begin, jumpToLatest } = usePageRequests(
    { token, chatId, activeChatRef, viewRef, editThread, setHasMoreOlder, showActionBanner, t },
    setLoadingOlder, setLoadingNewer, setHasMoreNewer, lastId, windowEnd,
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
      const cursor = older ? { before: anchor.id } : { after: anchor.id };
      const page = await api.listMessages(read.token, read.chatId, { limit: MESSAGE_PAGE_SIZE, ...cursor });
      const rows = latest.current;
      if (!read.isCurrent() || !sameEdges(messages, rows)) return;
      const { added, joined } = joinPage(rows, page.messages, older);
      const { window, cut } = pageWindow(picks, older, added, joined);
      editThread((prev) => read.inView() && prev === rows ? window : prev, older ? "older_page" : "newer_page");
      // The thread now ends on a row next to the ones before it, unless a cut kept some past the gap.
      if (!older || (cut === "newer" && !window.some((row) => row.id === gapRef.current))) gapRef.current = null;
      if (older) setHasMoreOlder(page.has_more);
      else setHasMoreNewer(page.has_more_after === true);
      if (cut) (cut === "newer" ? setHasMoreNewer : setHasMoreOlder)(true);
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
  }, [begin, requestRef, gapRef, chatLoading, stepHold, hasMoreOlder, hasMoreNewer, messages, latest, latestPicks, pageWindow, editThread, setHasMoreOlder, showActionBanner, t, jumpToLatest]);
  const loadOlderMessages = useCallback(() => loadPage(true), [loadPage]);
  const loadNewerMessages = useCallback(async () => {
    if (!hasGap()) return loadPage(false);
    if (lastId() === "streaming") return; // not under a reply being written; one never saved is no reason to wait
    const reading = jumpToLatest("chat.load_newer_failed");
    setLoadingNewer(true);
    await reading;
    // Another chat's page may be loading by now: that row is its own.
    if (!requestRef.current) setLoadingNewer(false);
  }, [hasGap, lastId, requestRef, jumpToLatest, loadPage]);
  useOlderHoldEvents({ held: heldOlder, step: stepHold, loadOlder: loadOlderMessages, topSeen,
    rows: readHeldRows(messages, liveEndTrim(chatLoading, hasMoreNewer, messages) !== null) });

  /** Show the window around `messageId`; false when it could not be read, or the end was asked for since. */
  const openAround = useCallback(async (messageId: string): Promise<boolean> => {
    const read = begin();
    if (!read) return false;
    stepHold({ type: "drop" });
    const picks = latestPicks.current;
    return readWindowAround(read, messageId, () => picks === latestPicks.current,
      { editThread, setHasMoreOlder, setHasMoreNewer, showActionBanner, t, requestRef, gapRef });
  }, [begin, requestRef, gapRef, latestPicks, stepHold, editThread, setHasMoreOlder, showActionBanner, t]);

  /** A new view (another chat, New chat): nothing in flight belongs to it. */
  const resetPaging = useCallback(() => {
    olderHeadRef.current = null;
    setSeenRows(null);
    dropRequests();
    stepHold({ type: "drop" });
    setLoadingOlder(false);
    setLoadingNewer(false);
    setHasMoreNewer(false);
  }, [dropRequests, stepHold, olderHeadRef, setSeenRows]);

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
