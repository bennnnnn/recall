import { useCallback, useRef, useState, type SetStateAction } from "react";
import { useFocusEffect } from "expo-router";

import { useReconnectRefresh } from "@/lib/network/useReconnectRefresh";

/**
 * A list a Settings page reads again each time it gains focus (archived chats,
 * signed-in devices), and once more when the API answers after an outage, while it
 * has focus, unless a read landed since the connection was lost (lib/network/useReconnectRefresh.ts).
 * A failed read sets `loadError` (and `loadFailure`, the error itself, for a page that words a
 * refusal) and keeps the rows it had: it must never look like an empty list. `read` must keep its identity. `readAt` says when a list `read` takes from a cache last
 * came from the server; without it, each read is one. Only the newest read lands, and a change
 * the page makes (`setItems`, after the server agreed) outdates every read still on its way: a
 * slow earlier read used to put a signed-out device back in the list.
 */
export function useFocusedList<T>(
  token: string | null,
  read: (token: string) => Promise<T[]>,
  readAt?: () => number | undefined,
) {
  const [items, setItems] = useState<T[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadFailure, setLoadFailure] = useState<unknown>(null);
  const landedAt = useRef<number | undefined>(undefined);
  const latest = useRef(0);

  const load = useCallback(async () => {
    if (!token) return;
    const own = ++latest.current;
    setLoading(true);
    setLoadFailure(null);
    try {
      const rows = await read(token);
      if (own !== latest.current) return;
      setItems(rows);
      landedAt.current = Date.now();
    } catch (error) {
      if (own === latest.current) setLoadFailure(error ?? new Error("list read failed"));
    } finally {
      if (own === latest.current) setLoading(false);
    }
  }, [token, read]);
  const change = useCallback((next: SetStateAction<T[]>) => {
    latest.current += 1;
    setLoading(false);
    setItems(next);
  }, []);

  useFocusEffect(
    useCallback(() => {
      void load();
    }, [load]),
  );
  useReconnectRefresh(() => void load(), { readAt: readAt ?? (() => landedAt.current) });

  return { items, setItems: change, loading, loadError: loadFailure !== null, loadFailure, load };
}
