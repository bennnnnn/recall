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

export function useBoundLiveEnd({ chatLoading, hasMoreNewer, messages, editThread, setHasMoreOlder, setHasMoreNewer }:
  {
    chatLoading: boolean; messages: Message[]; editThread: EditThread; setHasMoreOlder: Dispatch<SetStateAction<boolean>>;
    hasMoreNewer: boolean; setHasMoreNewer: (value: boolean) => void;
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
   * The window a page joined to the thread keeps, and the end it cut. An older page keeps the
   * oldest rows, unless a return to latest came while it was on its way or the reader is looking
   * at rows past them (review of #3166); then it is the newest rows, as a newer page keeps.
   */
  const pageWindow = useCallback((picks: number, older: boolean, added: number, joined: Message[]) => {
    const head = older ? boundedWindow(joined, true) : null;
    const keepHead = head !== null && picks === latestPicks.current && readerIn(head);
    const window = keepHead ? head : boundedWindow(joined, false);
    // Over the window untrimmed (rows still unsaved): the settle below finishes the prepend.
    olderHeadRef.current = keepHead && added > 0 && head === joined && joined.length > WINDOW_SIZE ? joined[0].id : null;
    const cut = window === joined ? null : keepHead ? "newer" : "older";
    return { window, cut };
  }, [readerIn]);
  // New turns and foreground refreshes can grow the live end without paging.
  useLayoutEffect(() => {
    const window = liveEndTrim(chatLoading, hasMoreNewer, messages);
    if (window === null) return;
    // The oldest rows are kept where the reader reads them: a page loaded after the hold timed
    // out (it could not evict the unsaved tail) and the reader still in it, or a reader at the
    // top whom the newest rows would leave (a held page then reads above them). Otherwise, the
    // newest; whichever way the reader went, by any path (review of #3166).
    const head = boundedWindow(messages, true);
    const older = readerIn(head) && (olderHeadRef.current === messages[0].id || !readerIn(window));
    olderHeadRef.current = null;
    const kept = older ? head : window;
    editThread((prev) => prev === messages ? kept : prev, older ? "older_page" : "newer_page");
    if (older) setHasMoreNewer(true);
    else setHasMoreOlder(true);
  }, [chatLoading, hasMoreNewer, messages, editThread, setHasMoreOlder, setHasMoreNewer, olderHeadRef, readerIn]);
  return { olderHeadRef, latestPicks, preferLatest, setSeenRows, pageWindow };
}
