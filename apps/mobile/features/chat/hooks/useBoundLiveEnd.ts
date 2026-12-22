import { useCallback, useLayoutEffect, useRef, type Dispatch, type SetStateAction } from "react";

import type { Message } from "@/lib/api";
import { boundedWindow, holdsSeen, WINDOW_SIZE, type SeenRows } from "@/features/chat/model/historyWindow";
import type { EditThread } from "@/features/chat/model/threadEdit";

/**
 * The window the live end is to be trimmed back to now, or null: the one rule `useBoundLiveEnd`
 * trims by and the "Load earlier" hold waits on.
 */
export function liveEndTrim(chatLoading: boolean, hasMoreNewer: boolean, messages: Message[]): Message[] | null {
  if (chatLoading || hasMoreNewer || messages.length <= WINDOW_SIZE) return null;
  const window = boundedWindow(messages, false);
  return window === messages ? null : window;
}

export function useBoundLiveEnd({ chatLoading, hasMoreNewer, messages, editThread, setHasMoreOlder, setHasMoreNewer, heldOlder }:
  {
    chatLoading: boolean; messages: Message[]; editThread: EditThread; setHasMoreOlder: Dispatch<SetStateAction<boolean>>;
    hasMoreNewer: boolean; setHasMoreNewer: (value: boolean) => void;
    /** An older page waits for the thread to settle ("Load earlier" tapped, `useOlderHold`). */
    heldOlder: boolean;
  }) {
  const olderHeadRef = useRef<string | null>(null);
  /** Counts returns to the live end: an older page asked for before one keeps no window over it. */
  const latestPicks = useRef(0);
  const preferLatest = useCallback(() => {
    olderHeadRef.current = null;
    latestPicks.current += 1;
  }, []);
  // The rows on screen, as the list last said: no window drops a row the reader is reading.
  const seen = useRef<SeenRows | null>(null);
  const setSeenRows = useCallback((rows: SeenRows | null) => { seen.current = rows; }, []);
  const readerIn = useCallback((rows: Message[]) => holdsSeen(rows, seen.current), []);
  /**
   * The window a page joined to the thread keeps, and the end it cut: the end the page was read
   * at, unless that drops a row on screen (review of #3166). An older page keeps the oldest rows
   * unless a return to latest came while it was on its way or the reader is past them; a newer
   * page keeps the newest unless the reader went back up to the oldest.
   */
  const pageWindow = useCallback((picks: number, older: boolean, added: number, joined: Message[]) => {
    const head = boundedWindow(joined, true);
    const tail = boundedWindow(joined, false);
    const keepHead = older ? picks === latestPicks.current && readerIn(head) : !readerIn(tail) && readerIn(head);
    const window = keepHead ? head : tail;
    // Over the window untrimmed (rows still unsaved): the settle below finishes the prepend.
    olderHeadRef.current = older && keepHead && added > 0 && head === joined && joined.length > WINDOW_SIZE ? joined[0].id : null;
    const cut = window === joined ? null : keepHead ? "newer" : "older";
    return { window, cut };
  }, [readerIn]);
  // New turns and foreground refreshes can grow the live end without paging.
  useLayoutEffect(() => {
    const window = liveEndTrim(chatLoading, hasMoreNewer, messages);
    if (window === null) return;
    // The newest rows are kept, as at any live end, unless an older page is involved and the
    // reader is in the oldest rows (review of #3166): one loaded after the hold timed out (it
    // could not evict the unsaved tail), or one held while the reader waits at the top, whom the
    // newest rows would leave (it then reads above them). A reader at the top with no older page
    // in play (live talk over the list, say) keeps the newest: the turn just saved among them.
    const head = boundedWindow(messages, true);
    const pageLanded = olderHeadRef.current === messages[0].id;
    const older = readerIn(head) && (pageLanded || (heldOlder && !readerIn(window)));
    olderHeadRef.current = null;
    const kept = older ? head : window;
    editThread((prev) => prev === messages ? kept : prev, older ? "older_page" : "newer_page");
    if (older) setHasMoreNewer(true);
    else setHasMoreOlder(true);
  }, [chatLoading, hasMoreNewer, messages, editThread, setHasMoreOlder, setHasMoreNewer, olderHeadRef, readerIn, heldOlder]);
  return { olderHeadRef, latestPicks, preferLatest, setSeenRows, pageWindow };
}
