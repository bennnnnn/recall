import { useCallback, useLayoutEffect, useRef, type Dispatch, type SetStateAction } from "react";

import type { Message } from "@/lib/api";
import { boundedWindow, WINDOW_SIZE } from "@/features/chat/model/historyWindow";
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
  // The newest row on screen, as the list last said: no window drops what the reader is reading.
  const newestSeen = useRef<string | null>(null);
  const setNewestSeen = useCallback((id: string | null) => { newestSeen.current = id; }, []);
  const readerIn = useCallback((rows: Message[]) =>
    newestSeen.current === null || rows.some((row) => row.id === newestSeen.current), []);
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
    // A page loaded after the hold timed out could not evict the unsaved tail. Finish that
    // prepend when it becomes safe, keeping the page just requested, unless the reader is
    // looking at rows past it, gone back down by any path (a retry, by hand; review of #3166).
    const head = olderHeadRef.current === messages[0].id ? boundedWindow(messages, true) : null;
    const older = head !== null && readerIn(head);
    olderHeadRef.current = null;
    const kept = older ? head : window;
    editThread((prev) => prev === messages ? kept : prev, older ? "older_page" : "newer_page");
    if (older) setHasMoreNewer(true);
    else setHasMoreOlder(true);
  }, [chatLoading, hasMoreNewer, messages, editThread, setHasMoreOlder, setHasMoreNewer, olderHeadRef, readerIn]);
  return { olderHeadRef, latestPicks, preferLatest, setNewestSeen, pageWindow };
}
