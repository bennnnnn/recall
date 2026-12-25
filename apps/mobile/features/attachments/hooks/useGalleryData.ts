import { useCallback, useEffect, useLayoutEffect, useRef, useState, type MutableRefObject } from "react";
import { useFocusEffect } from "expo-router";

import { useAuth } from "@/contexts/AuthContext";
import { useReconnectRefresh } from "@/lib/network/useReconnectRefresh";
import { getSessionGeneration } from "@/lib/auth/session";
import {
  fetchGalleryNextPage,
  fetchGalleryPage,
  galleryPageReadAt,
  getCachedGalleryPage,
  isGalleryPageFresh,
  removeCachedGalleryItem,
  type GalleryPage,
} from "@/features/attachments/model/galleryListCache";
import {
  GALLERY_SEARCH_DEBOUNCE_MS,
  galleryListCacheKey,
  type GalleryFilter,
} from "@/features/attachments/model/gallery";

const NOTHING_READ: GalleryPage = { items: [], hasMore: false };

/** Pull to refresh; the latest pull clears its spinner. `run` is false when the read failed and
 * older items stayed. */
function usePull() {
  const [pulling, setPulling] = useState(false);
  const latestRef = useRef(0);
  const run = useCallback(async (read: () => Promise<boolean>): Promise<boolean> => {
    const pull = ++latestRef.current;
    setPulling(true);
    const ok = await read();
    if (pull !== latestRef.current) return true;
    setPulling(false);
    return ok;
  }, []);
  const stop = useCallback(() => setPulling(false), []);
  return { pulling, run, stop };
}

type ReadOptions = { reset?: boolean; silent?: boolean; force?: boolean; whole?: boolean };

/** Each view's (filter, search, account) last first page asked for, and its last next page. */
type Asked = { key: string; first?: Promise<boolean>; next: number };

/** `read`, its last first page noted, for a next page that lands with it to show after it. */
function useNotedReads(read: (options?: ReadOptions) => Promise<boolean>, key: string, askedRef: MutableRefObject<Asked>) {
  return useCallback((options: ReadOptions = {}) => {
    const task = read(options);
    if (options.reset ?? true) askedRef.current = { ...askedRef.current, key, first: task };
    return task;
  }, [read, key, askedRef]);
}

/** Whether a next page a newer read overtook still has something to say: its view is shown, that
 * view's first page landed, and no next page was asked for since. */
async function stillLast(askedRef: MutableRefObject<Asked>, key: string, next: number): Promise<boolean> {
  if (askedRef.current.key !== key || !(await askedRef.current.first)) return false;
  return askedRef.current.key === key && askedRef.current.next === next;
}

/** The rows on screen, and what failed: the list, or over shown rows page 1 again or the next. */
function useShownPage(snapshot: GalleryPage | undefined) {
  const [page, setPage] = useState(snapshot ?? NOTHING_READ);
  const [error, setError] = useState(false);
  const [pageError, setPageError] = useState<false | "refresh" | "more">(false);
  const land = useCallback((next: GalleryPage) => { setPage(next); setError(false); setPageError(false); }, []);
  return { ...page, error, pageError, setPage, setError, setPageError, land };
}

export function useGalleryData(filter: GalleryFilter, searchQuery: string) {
  const { token } = useAuth();
  const trimmedQuery = searchQuery.trim();
  const [debouncedQuery, setDebouncedQuery] = useState(trimmedQuery);
  const session = getSessionGeneration();
  const cacheKey = `${session}:${galleryListCacheKey(filter, debouncedQuery)}`;
  const snapshot = getCachedGalleryPage(filter, debouncedQuery);

  const [pageKey, setPageKey] = useState(cacheKey);
  const { items, hasMore, error, pageError, setPage, setError, setPageError, land } = useShownPage(snapshot);
  const [loading, setLoading] = useState(!snapshot);
  const [loadingMore, setLoadingMore] = useState(false);
  const inFlightRef = useRef(false);
  const genRef = useRef(0);
  const askedRef = useRef<Asked>({ key: cacheKey, next: 0 });
  const failedResetRef = useRef(true);

  const pull = usePull();
  // Another filter, search or account: a read still out for the last one lands nowhere.
  const viewRef = useRef(cacheKey);
  useLayoutEffect(() => { viewRef.current = cacheKey; genRef.current += 1; inFlightRef.current = false; }, [cacheKey]);
  if (pageKey !== cacheKey) {
    setPageKey(cacheKey);
    land(snapshot ?? NOTHING_READ);
    setLoading(!snapshot);
    setLoadingMore(false);
    pull.stop();
  }

  useEffect(() => {
    const handle = setTimeout(() => setDebouncedQuery(trimmedQuery), GALLERY_SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(handle);
  }, [trimmedQuery]);

  /** Resolves false when the page could not be fetched (stale or skipped loads resolve true). */
  const read = useCallback(
    async (options: ReadOptions = {}): Promise<boolean> => {
      if (!token || session !== getSessionGeneration()) return true;
      const reset = options.reset ?? true;
      if (!reset && inFlightRef.current) return true;

      if (reset) genRef.current += 1;
      if (reset && !options.force && isGalleryPageFresh(filter, debouncedQuery)) {
        const cached = getCachedGalleryPage(filter, debouncedQuery);
        if (cached) {
          land(cached);
          setLoading(false);
          setLoadingMore(false);
          inFlightRef.current = false;
          return true;
        }
      }

      const gen = genRef.current;
      const next = reset ? 0 : ++askedRef.current.next;
      inFlightRef.current = true;
      const cached = getCachedGalleryPage(filter, debouncedQuery);
      if (!options.silent) {
        if (reset && !cached) setLoading(true);
        else if (!reset) setLoadingMore(true);
      }
      try {
        const result = reset
          ? await fetchGalleryPage(token, filter, debouncedQuery, { force: options.force, whole: options.whole })
          : await fetchGalleryNextPage(token, filter, debouncedQuery);
        if (gen !== genRef.current || session !== getSessionGeneration()) {
          // A first page read since kept the rows this next page continues: once that one shows,
          // it still shows here, or says that it failed. That one failed: its own error stands.
          if (reset || !(await stillLast(askedRef, cacheKey, next)) || viewRef.current !== cacheKey) return true;
          if (!result.error) land(getCachedGalleryPage(filter, debouncedQuery) ?? result.data); // less any deleted since
          else if (result.error.name !== "SessionChangedError") {
            failedResetRef.current = false;
            setPageError("more");
          }
          return true;
        }
        if (result.error) {
          failedResetRef.current = reset;
          if (reset && !cached) setError(true);
          else setPageError(reset ? "refresh" : "more");
          return false;
        }
        land(result.data);
        return true;
      } finally {
        if (gen === genRef.current) {
          inFlightRef.current = false;
          setLoading(false);
          setLoadingMore(false);
        }
      }
    },
    [cacheKey, debouncedQuery, filter, token, session, land, setError, setPageError],
  );
  const load = useNotedReads(read, cacheKey, askedRef);

  useFocusEffect(
    useCallback(() => {
      void load({ reset: true });
      return () => { genRef.current += 1; inFlightRef.current = false; };
    }, [load]),
  );
  // The API back after an outage: the page read again, as coming back to the screen reads it.
  useReconnectRefresh(() => void load({ reset: true }), {
    readAt: () => galleryPageReadAt(filter, debouncedQuery),
  });

  const { run } = pull;
  const refresh = useCallback(
    () => run(() => load({ reset: true, silent: true, force: true, whole: true })), [run, load]);

  const loadMore = useCallback(() => {
    if (!hasMore || loadingMore || loading || pageError || inFlightRef.current) return;
    void load({ reset: false });
  }, [hasMore, load, loading, loadingMore, pageError]);

  const retryPage = useCallback(() => load({ reset: failedResetRef.current, force: failedResetRef.current }), [load]);

  const removeItem = useCallback((id: string) => {
    removeCachedGalleryItem(id);
    setPage((page) => ({ ...page, items: page.items.filter((row) => row.id !== id) }));
  }, [setPage]);

  return {
    items,
    loading,
    loadingMore,
    error,
    pageError,
    retryPage,
    pullRefreshing: pull.pulling,
    refresh,
    loadMore,
    retry: load,
    removeItem,
  };
}
