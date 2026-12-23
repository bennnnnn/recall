import { useCallback, useRef, useState, type SetStateAction } from "react";
import { useFocusEffect } from "expo-router";

import { useReconnectRefresh } from "@/lib/network/useReconnectRefresh";

/**
 * A list a Settings page reads again each time it gains focus (archived chats,
 * signed-in devices), and once more when the API answers after an outage, while it
 * has focus, unless a read landed since the connection was lost and no newer failure remains.
 * A failed read sets `loadError` (and `loadFailure`, the error itself, for a page that words a
 * refusal) and keeps the rows it had: it must never look like an empty list. `read` and `ends` must
 * keep their identity. `readAt` says when a list `read` takes from a cache last
 * came from the server; without it, each read is one.
 *
 * A read lands unless a newer read already did, or a change the page made since it started
 * (`setItems`, after the server agreed): a slow earlier read used to put a signed-out device back
 * in the list. A read the change outdated is made again, from after it, with no loading state and
 * no failure shown.
 * `addItems` adds rows (a next page) and outdates nothing. A failure `ends` says the list is gone
 * (the feature turned off on the server) takes its rows with it: they no longer work.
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
  /** Reads numbered up to this land nothing: a newer one landed, or the page changed its list. */
  const outdatedUpTo = useRef(0);
  /** Reads on their way. */
  const reading = useRef(0);
  /** The read whose failure shows: only a newer read landing clears it. */
  const failedRead = useRef(0);
  /** The rows as last set, before React paints them: two changes in one tick each see the other. */
  const rows = useRef<T[]>([]);
  const show = useCallback((next: SetStateAction<T[]>) => {
    rows.current = typeof next === "function" ? next(rows.current) : next;
    setItems(rows.current);
  }, []);

  const readList = useCallback(async (background: boolean) => {
    if (!token) return;
    const own = ++latest.current;
    reading.current += 1;
    if (!background) {
      setLoading(true);
      // Over rows shown, a failure line stays until a read lands: cleared at the start, it went for
      // the whole read and the rows jumped twice. An empty list's error gives way to the read at
      // once, so its Retry shows it is reading.
      if (rows.current.length === 0) setLoadFailure(null);
    }
    try {
      const fresh = await read(token);
      if (own <= outdatedUpTo.current) return;
      outdatedUpTo.current = own;
      // An older read's rows show, under a newer read's failure: they may still be out of date.
      if (own > failedRead.current) {
        setLoadFailure(null);
        landedAt.current = Date.now();
      }
      show(fresh);
    } catch (error) {
      // Only the last read's failure shows: a change outdating it reads again, after it. The read a
      // change makes stays quiet (the change worked and shows); the next focus reads again.
      if (own !== latest.current) return;
      const gone = ends?.(error) === true;
      if (background && !gone) return;
      failedRead.current = own;
      setLoadFailure(error ?? new Error("list read failed"));
      if (gone) {
        outdatedUpTo.current = own;
        show([]);
      }
    } finally {
      reading.current -= 1;
      if (own === latest.current) setLoading(false);
    }
  }, [token, read, ends, show]);
  const load = useCallback(() => readList(false), [readList]);
  const change = useCallback((next: SetStateAction<T[]>) => {
    const outdated = reading.current > 0;
    outdatedUpTo.current = latest.current;
    setLoading(false);
    // The page emptied its list (the last row deleted): it is the empty list now, not the failure
    // a read over its rows left.
    show(next);
    if (!rows.current.length) setLoadFailure(null);
    // The rows it was bringing may be newer than the page's (another device signed in): read again.
    if (outdated) void readList(true);
  }, [readList, show]);

  useFocusEffect(
    useCallback(() => {
      void load();
    }, [load]),
  );
  // A late response can also advance the shared cache clock while a newer failure still shows.
  useReconnectRefresh(() => void load(), {
    readAt: loadFailure !== null ? undefined : readAt ?? (() => landedAt.current),
  });

  return { items, setItems: change, addItems: show, loading, loadError: loadFailure !== null, loadFailure, load };
}
