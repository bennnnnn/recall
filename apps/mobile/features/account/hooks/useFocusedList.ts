import { useCallback, useEffect, useMemo, useRef, useState, type SetStateAction } from "react";
import { AppState } from "react-native";
import { useFocusEffect } from "expo-router";

import { onAppStateChange } from "@/lib/foregroundRefresh";
import { useLatestRef } from "@/lib/latestRef";
import { ApiRequestError } from "@/lib/api/errorBody";
import { isServerUnreachable } from "@/lib/api/deadline";
import { connectionDown } from "@/lib/network/reconnectRefresh";
import { retryDelayMs } from "@/lib/network/retryDelay";
import { useReconnectRefresh } from "@/lib/network/useReconnectRefresh";

/**
 * A failed read over rows, read again by itself while the page has focus (`failed`), each wait
 * longer, from 6 s to a minute; a landed read starts the waits over (`landed`). In the background
 * nothing is read: a read owed there is made on the return. A read left to an outage's end
 * (`outage`) is owed too: the connection's own read may never come (Home pressed during its wait,
 * or the API back while the app was away), and the return reads it then (review of #3197). While a
 * read is owed (`owes`), no `readAt` skips the read the API's return makes. `watch` runs while the
 * page has focus.
 */
function useReadAgain(readAgain: { current: () => void }) {
  const focused = useRef(false);
  const notBefore = useRef(0);
  /** In the background; `owed`: a read again put off to the return. */
  const away = useRef({ now: false, owed: false });
  const retry = useRef<{ timer: ReturnType<typeof setTimeout> | null; tries: number }>({ timer: null, tries: 0 });
  const stop = useCallback(() => {
    if (retry.current.timer) clearTimeout(retry.current.timer);
    retry.current.timer = null;
  }, []);
  const failed = useCallback((minimum = 0) => {
    if (!focused.current) return;
    notBefore.current = Math.max(notBefore.current, Date.now() + minimum);
    if (away.current.now) away.current.owed = true;
    else retry.current.timer = setTimeout(() => readAgain.current(), Math.max(notBefore.current - Date.now(), retryDelayMs(2 + retry.current.tries++)));
  }, [readAgain]);
  const outage = useCallback(() => {
    if (focused.current) away.current.owed = true;
  }, []);
  // A read that landed ends any retry a newer read's failure set (review of #3197), and pays
  // what an outage owed.
  const landed = useCallback(() => {
    retry.current.tries = 0;
    notBefore.current = 0;
    away.current.owed = false;
    stop();
  }, [stop]);
  const resume = useCallback((read: () => void, onFocus = false) => {
    if (!focused.current) return;
    if (away.current.now && (!onFocus || notBefore.current > Date.now())) {
      away.current.owed = true;
      return;
    }
    stop();
    const remaining = notBefore.current - Date.now();
    if (remaining > 0) retry.current.timer = setTimeout(() => readAgain.current(), remaining);
    else read();
  }, [readAgain, stop]);
  const watch = useCallback(() => {
    focused.current = true;
    // Left in the background and blurred before the return (a push opened a chat): the page comes
    // back in the foreground, and its retries must run (review of #3197).
    away.current = { now: AppState.currentState === "background", owed: false };
    // A new visit starts the waits over at 6 s (review of #3197).
    retry.current.tries = 0;
    const stopAppState = onAppStateChange((state, returned) => {
      if (state === "background") {
        away.current.now = true;
        if (retry.current.timer) away.current.owed = true;
        stop();
      } else if (state === "active") {
        away.current.now = false;
        // Only a return from the background pays what is owed: a glance at Control Centre or Face
        // ID ("inactive", then back) read nothing (review of #3197).
        if (!returned) return;
        if (away.current.owed) resume(readAgain.current);
        away.current.owed = false;
      }
    });
    return () => {
      focused.current = false;
      stopAppState();
      stop();
    };
  }, [readAgain, resume, stop]);
  /** An outage's read is still owed: a read that landed before it failed does not pay it. */
  const owes = useCallback(() => away.current.owed, []);
  /** A read again already failed since the last one landed. */
  const failing = useCallback(() => retry.current.tries > 0, []);
  return useMemo(
    () => ({ stop, failed, outage, landed, watch, owes, failing, resume }),
    [stop, failed, outage, landed, watch, owes, failing, resume],
  );
}

/**
 * A list a Settings page reads again each time it gains focus (archived chats,
 * signed-in devices), and once more when the API answers after an outage, while it
 * has focus, unless a read landed since the connection was lost and none made during the outage
 * failed since (lib/network/useReconnectRefresh.ts).
 * A failed read sets `loadError` (and `loadFailure`, the error itself, for a page that words a
 * refusal) and keeps the rows it had: it must never look like an empty list. `read` and `ends` must
 * keep their identity. `readAt` says when a list `read` takes from a cache last
 * came from the server; without it, each read is one. A read lands unless rows newer than it
 * already did, or a change the page made since it started (`setItems`, after the server agreed):
 * a slow earlier read used to put a signed-out device back in the list. A newer read only on its
 * way outdates nothing: it may fail (review of #3197). A read it outdated is
 * made again, from after the change, in the background: no loading state, and its first failure
 * not shown (the change the page shows already worked), unless it finds the list gone (`ends`);
 * its retry failing too shows the failure (review of #3197). Over a list the change emptied it is
 * read again once by itself, as over rows; its failure then shows with the empty list's Retry.
 * `addItems` adds rows (a next page) and
 * outdates nothing. A failure `ends` says the list is gone (the feature turned off on the server)
 * takes its rows with it: they no longer work, and a later failure of another kind must not show
 * them again (review of #3197). A failed read over rows is read again by itself while the page has
 * focus, each wait longer, from 6 s to a minute: the page's failure line has no button (review of
 * #3197). Not during an outage the connection check found: the read its end makes reads it. Not in the
 * background, where the page keeps its focus: a read owed there is made on the return.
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
  /** The read a retry makes: the latest `readList`, which the retry is scheduled from. */
  const readAgain = useRef<() => void>(() => {});
  const again = useReadAgain(readAgain);

  const readList = useCallback(async (background: boolean) => {
    if (!token) return;
    again.stop();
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
      again.landed();
    } catch (error) {
      // Only the last read's failure shows: a change outdating it reads again, after it. A
      // background read's first failure stays quiet; one failing again (its retries) shows, or a
      // page whose change made it would retry unseen for as long as the server fails (review of
      // #3197).
      const gone = own === latest.current && ends?.(error) === true;
      const shows = own === latest.current && (!background || again.failing());
      if (gone || shows) setLoadFailure(error ?? new Error("list read failed"));
      if (gone) {
        outdatedUpTo.current = own;
        setItems([]);
      } else if (own === latest.current && (shown.current || (background && !shows))) {
        // No answer during an outage the connection check found waits for the read its return
        // makes (`useReconnectRefresh`), owed to the app's return if that read is lost: a retry
        // before then only fails again. A timeout with the API up is no outage: no such read
        // comes, so it is read again here (review of #3197).
        if (isServerUnreachable(error) && connectionDown()) again.outage();
        else again.failed(error instanceof ApiRequestError ? error.retryAfterMs ?? 0 : 0);
      }
    } finally {
      reading.current -= 1;
      if (own === latest.current) setLoading(false);
    }
  }, [token, read, shown, ends, again]);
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
      const stopWatching = again.watch();
      again.resume(load, true);
      return stopWatching;
    }, [load, again]),
  );
  // A read the outage owes is made when the API answers, even if an older read landed after the
  // connection was lost: that read came before the failure the outage owes (review of #3197).
  const readSince = useCallback(
    () => (again.owes() ? undefined : (readAt ?? (() => landedAt.current))()),
    [again, readAt],
  );
  useReconnectRefresh(() => again.resume(load), { readAt: readSince });

  return { items, setItems: change, addItems: setItems, loading, loadError: loadFailure !== null, loadFailure, load };
}
