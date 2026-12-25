import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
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

/** A view's (filter, search, account) last first page asked for, its last next page, and that
 * page while it is out; `queued`, that one is wanted once the first has landed. */
type Asked = { first?: Promise<boolean>; next: number; out: number; queued?: boolean };

/** What each view asked for: a page of one says nothing of another's. */
function useAsked(key: string): () => Asked {
  const views = useRef(new Map<string, Asked>());
  return useCallback(() => {
    const asked = views.current.get(key) ?? { next: 0, out: 0 };
    views.current.set(key, asked);
    return asked;
  }, [key]);
}

/** `read`, its last first page noted, for a next page that lands with it to show after it. */
function useNotedReads(read: (options?: ReadOptions) => Promise<boolean>, askedOf: () => Asked) {
  return useCallback((options: ReadOptions = {}) => {
    const task = read(options);
    if (options.reset ?? true) askedOf().first = task;
    return task;
  }, [read, askedOf]);
}

/** Whether a next page a newer read overtook still has something to say: its view's first page
 * landed, and no next page was asked for since. */
async function stillLast(asked: Asked, next: number): Promise<boolean> {
  return (await latestFirst(asked)) && asked.next === next;
}

/** How the view's last first page asked for ended: a pull can overtake the one under way. */
async function latestFirst(asked: Asked): Promise<boolean> {
  const first = asked.first;
  const ok = Boolean(await first);
  return asked.first === first ? ok : latestFirst(asked);
}

/** Reads the next page. Asked for under the first page's read, once that has landed: it
 * can leave nothing changed to ask again on (the photo viewer near its last photo). */
function useLoadMore(
  load: (options: ReadOptions) => Promise<boolean>, askedOf: () => Asked,
  { wanted, loading, inFlightRef, viewRef, cacheKey }: {
    wanted: boolean; loading: boolean; inFlightRef: RefObject<boolean>; viewRef: RefObject<string>; cacheKey: string;
  },
) {
  return useCallback(() => {
    if (!wanted) return;
    if (!loading && !inFlightRef.current) return void load({ reset: false });
    const asked = askedOf();
    if (asked.queued) return;
    asked.queued = true;
    void latestFirst(asked).then((ok) => {
      asked.queued = false;
      if (ok && !asked.out && viewRef.current === cacheKey) void load({ reset: false });
    });
  }, [load, askedOf, wanted, loading, inFlightRef, viewRef, cacheKey]);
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
  const askedOf = useAsked(cacheKey);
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
      const asked = askedOf();
      if (!reset && inFlightRef.current) return true;

      if (reset) genRef.current += 1;
      if (reset && !options.force && isGalleryPageFresh(filter, debouncedQuery)) {
        const cached = getCachedGalleryPage(filter, debouncedQuery);
        if (cached) {
          land(cached);
          setLoading(false);
          setLoadingMore(asked.out > 0);
          inFlightRef.current = false;
          return true;
        }
      }

      const gen = genRef.current;
      const next = reset ? 0 : (asked.out = ++asked.next);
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
          if (reset || !(await stillLast(asked, next)) || viewRef.current !== cacheKey) return true;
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
        if (asked.out === next) asked.out = 0;
        if (gen === genRef.current) {
          inFlightRef.current = false;
          setLoading(false);
        }
        // A next page the first page's read kept is still on its way.
        if (gen === genRef.current || (!reset && viewRef.current === cacheKey)) setLoadingMore(asked.out > 0);
      }
    },
    [askedOf, cacheKey, debouncedQuery, filter, token, session, land, setError, setPageError],
  );
  const load = useNotedReads(read, askedOf);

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

  const wanted = hasMore && !loadingMore && !pageError;
  const loadMore = useLoadMore(load, askedOf, { wanted, loading, inFlightRef, viewRef, cacheKey });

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
