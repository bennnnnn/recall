import { useCallback, useEffect, useRef, useState, type SetStateAction } from "react";
import { useFocusEffect } from "expo-router";

import { useLatestRef } from "@/lib/latestRef";
import { retryDelayMs } from "@/lib/network/retryDelay";
import { useReconnectRefresh } from "@/lib/network/useReconnectRefresh";

/**
 * A list a Settings page reads again each time it gains focus (archived chats,
 * signed-in devices), and once more when the API answers after an outage, while it
 * has focus, unless a read landed since the connection was lost (lib/network/useReconnectRefresh.ts).
 * A failed read sets `loadError` (and `loadFailure`, the error itself, for a page that words a
 * refusal) and keeps the rows it had: it must never look like an empty list. `read` must keep its identity. `readAt` says when a list `read` takes from a cache last
 * came from the server; without it, each read is one. A read lands unless rows newer than it
 * already did, or a change the page made since it started (`setItems`, after the server agreed):
 * a slow earlier read used to put a signed-out device back in the list. A newer read only on its
 * way outdates nothing: it may fail (review of #3197). A read it outdated is
 * made again, from after the change, in the background: no loading state, and no failure shown
 * for it (the change the page shows already worked). `addItems` adds rows (a next page) and
 * outdates nothing. A failure `ends` says the list is gone (the feature turned off on the server)
 * takes its rows with it: they no longer work, and a later failure of another kind must not show
 * them again (review of #3197). A failed read over rows, the connection up (a 500, a 429: no
 * reconnect will come), is read again by itself while the page has focus, each wait longer, from
 * 6 s to a minute: the page's failure line has no button (review of #3197).
 */
export function useFocusedList<T>(
  token: string | null,
  read: (token: string) => Promise<T[]>,
  readAt?: () => number | undefined,
  ends?: (error: unknown) => boolean,
) {
  const [items, setItems] = useState<T[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadFailure, setLoadFailure] = useState<unknown>(null);
  const landedAt = useRef<number | undefined>(undefined);
  /** The last read's number. */
  const latest = useRef(0);
  /** Reads numbered up to this land nothing: newer rows landed, or the page changed its list. */
  const outdatedUpTo = useRef(0);
  /** Reads on their way. */
  const reading = useRef(0);
  const shownRows = useLatestRef(items);
  const shown = useLatestRef(items.length > 0);
  const focused = useRef(false);
  const retry = useRef<{ timer: ReturnType<typeof setTimeout> | null; tries: number }>({ timer: null, tries: 0 });
  /** The read a retry makes: the latest `readList`, which the retry is scheduled from. */
  const readAgain = useRef<() => void>(() => {});
  const stopRetry = useCallback(() => {
    if (retry.current.timer) clearTimeout(retry.current.timer);
    retry.current.timer = null;
  }, []);

  const readList = useCallback(async (background: boolean) => {
    if (!token) return;
    stopRetry();
    const own = ++latest.current;
    reading.current += 1;
    if (!background) {
      setLoading(true);
      // Over rows shown, a failure line stays until a read lands: cleared at the start, it went for
      // the whole read and the rows jumped twice (review of #3197). An empty list's error gives way
      // to the read at once, so its Retry shows it is reading.
      if (!shown.current) setLoadFailure(null);
    }
    try {
      const rows = await read(token);
      if (own <= outdatedUpTo.current) return;
      outdatedUpTo.current = own;
      setLoadFailure(null);
      setItems(rows);
      landedAt.current = Date.now();
      retry.current.tries = 0;
    } catch (error) {
      // Only the last read's failure shows: a change outdating it reads again, after it.
      const gone = own === latest.current && ends?.(error) === true;
      if (gone || (own === latest.current && !background)) setLoadFailure(error ?? new Error("list read failed"));
      if (gone) {
        outdatedUpTo.current = own;
        setItems([]);
      } else if (own === latest.current && shown.current && focused.current) {
        retry.current.timer = setTimeout(() => readAgain.current(), retryDelayMs(2 + retry.current.tries++));
      }
    } finally {
      reading.current -= 1;
      if (own === latest.current) setLoading(false);
    }
  }, [token, read, shown, ends, stopRetry]);
  useEffect(() => {
    readAgain.current = () => void readList(true);
  }, [readList]);
  const load = useCallback(() => readList(false), [readList]);
  const change = useCallback((next: SetStateAction<T[]>) => {
    const outdated = reading.current > 0;
    outdatedUpTo.current = latest.current;
    setLoading(false);
    setItems(next);
    // The page emptied its list (the last row deleted): it is the empty list now, not the failure
    // a read over its rows left (review of #3197).
    const rows = typeof next === "function" ? next(shownRows.current) : next;
    if (!rows.length) setLoadFailure(null);
    // The rows it was bringing may be newer than the page's (another device signed in): read again.
    if (outdated) void readList(true);
  }, [readList, shownRows]);

  useFocusEffect(
    useCallback(() => {
      focused.current = true;
      void load();
      return () => {
        focused.current = false;
        stopRetry();
      };
    }, [load, stopRetry]),
  );
  useReconnectRefresh(() => void load(), { readAt: readAt ?? (() => landedAt.current) });

  return { items, setItems: change, addItems: setItems, loading, loadError: loadFailure !== null, loadFailure, load };
}
