import { api, type AttachmentListItem, type Page } from "@/lib/api";
import { onAppEvent } from "@/lib/appEvents";
import { CONTEXT_REFRESH_STALE_MS } from "@/lib/cache/freshness";
import { rowsBelow } from "@/lib/cache/pagedRows";
import { asError, SessionResourceCache, sessionChanged, type ResourceResult } from "@/lib/cache/sessionResource";
import { GALLERY_PAGE_SIZE, galleryListCacheKey, galleryListParams, mergeGalleryItems, type GalleryFilter } from "@/features/attachments/model/gallery";

export type GalleryPage = { items: AttachmentListItem[]; hasMore: boolean };
/** The rows shown, where the next page starts, and which first page they grew from. */
type GalleryEntry = { page: GalleryPage; nextCursor: string | null; lineage: number };
type NextPageRead = { lineage: number; task: Promise<ResourceResult<GalleryPage>> };
type GallerySession = {
  /** Deleted this session; an earlier read must not bring them back. */
  removed: Set<string>;
  next: Map<string, NextPageRead>;
  /** Pulls to refresh, waiting on the read before them or running. */
  whole: Map<string, Promise<ResourceResult<GalleryPage>>>;
  lineages: number;
};
type ListResponse = Page<AttachmentListItem>;
/** One entry per filter and search; typing a search must not keep every query forever. */
const MAX_GALLERY_QUERIES = 20;

const resource = new SessionResourceCache<string, GalleryEntry, GallerySession>({
  staleMs: CONTEXT_REFRESH_STALE_MS,
  maxEntries: MAX_GALLERY_QUERIES,
  sessionState: () => ({ removed: new Set(), next: new Map(), whole: new Map(), lineages: 0 }),
});

function firstEntry(page: GalleryPage, nextCursor: string | null): GalleryEntry {
  return { page, nextCursor, lineage: ++resource.state().lineages };
}
/**
 * A fresh first page over a list that read further: it replaces only what it covers, and the
 * pages below it stay, with their cursor (as the chat list's `keepLoadedPages`). A read made
 * when the connection came back put the Library back to its first page, under the user's thumb.
 * Replaced whole when nothing in it leads into the rows below: a page of new files, or a short
 * one: the server leaves out a file it lost, maybe the very row the next page starts after.
 */
function withLoadedPages(shown: GalleryEntry | undefined, fresh: GalleryEntry): GalleryEntry {
  if (!shown || !fresh.page.hasMore) return fresh;
  const held = new Set(fresh.page.items.map((row) => row.id));
  const below = rowsBelow(shown.page.items, fresh.page.items, { same: (a, b) => a.id === b.id, inPage: (row) => held.has(row.id) });
  // The same end and the same cursor: a next page being read still goes on from here.
  if (!below || (!below.length && shown.nextCursor !== fresh.nextCursor)) return fresh;
  return { ...shown, page: { ...shown.page, items: [...fresh.page.items, ...below] } };
}
function keptRows(response: ListResponse): AttachmentListItem[] {
  const { removed } = resource.state();
  return response.items.filter((row) => !removed.has(row.id));
}
function readRows(token: string, filter: GalleryFilter, query: string, cursor: string | null): Promise<ListResponse> {
  return api.listAttachments(token, {
    ...galleryListParams(filter), ...(query ? { q: query } : {}), limit: GALLERY_PAGE_SIZE, ...(cursor ? { cursor } : {}),
  });
}
function pageResult(result: ResourceResult<GalleryEntry>): ResourceResult<GalleryPage> {
  return result.error
    ? { data: result.data?.page ?? null, error: result.error }
    : { data: result.data.page, error: null };
}
function withoutItem(entry: GalleryEntry, id: string): GalleryEntry {
  const items = entry.page.items.filter((item) => item.id !== id);
  // The cursor names the last row read, so a deleted row cannot shift the next page.
  return items.length === entry.page.items.length ? entry : { ...entry, page: { ...entry.page, items } };
}

export function getCachedGalleryPage(filter: GalleryFilter, query: string): GalleryPage | undefined {
  return resource.get(galleryListCacheKey(filter, query))?.page;
}
export function isGalleryPageFresh(filter: GalleryFilter, query: string): boolean {
  const key = galleryListCacheKey(filter, query);
  return resource.isFresh(key) && !resource.state().whole.has(key);
}
/** When the first page of this filter and search last came from the server this sign-in. */
export function galleryPageReadAt(filter: GalleryFilter, query: string): number | undefined {
  return resource.fetchedAt(galleryListCacheKey(filter, query));
}
/** Tests only: a completed first-page read, already in the cache. The app fills it with `fetchGalleryPage`. */
export function seedGalleryPageForTest(filter: GalleryFilter, query: string, page: GalleryPage, nextCursor: string | null = null): void {
  resource.set(galleryListCacheKey(filter, query), firstEntry(page, nextCursor));
}
export function invalidateGalleryCache(): void {
  resource.invalidate();
}
// Deleted chats take their photos with them; a picture saved into a chat joins the gallery.
onAppEvent("chatsDeleted", invalidateGalleryCache);
onAppEvent("attachmentAdded", invalidateGalleryCache);
export function removeCachedGalleryItem(id: string): void {
  resource.state().removed.add(id);
  resource.updateEach((entry) => withoutItem(entry, id));
}

/** `whole` (pulled to refresh, at the top): the list is read anew, renamed chats and all, once
 * any read already running, which keeps the pages below, has landed. A read asked for while one
 * waits or runs (the screen or the API back, a filter left and come back to) is that one. */
export async function fetchGalleryPage(
  token: string, filter: GalleryFilter, query: string, opts?: { force?: boolean; whole?: boolean },
): Promise<ResourceResult<GalleryPage>> {
  const key = galleryListCacheKey(filter, query);
  const { whole } = resource.state();
  if (!opts?.whole) return whole.get(key) ?? readFirstPage(token, filter, query, opts);
  const task = readFirstPage(token, filter, query, opts);
  whole.set(key, task);
  try { return await task; }
  finally { if (whole.get(key) === task) whole.delete(key); }
}

async function readFirstPage(
  token: string, filter: GalleryFilter, query: string, opts?: { force?: boolean; whole?: boolean },
): Promise<ResourceResult<GalleryPage>> {
  const result = await resource.fetch(galleryListCacheKey(filter, query), token, async () => {
    const response = await readRows(token, filter, query, null);
    const fresh = firstEntry({ items: keptRows(response), hasMore: response.next_cursor !== null }, response.next_cursor);
    const short = response.items.length < GALLERY_PAGE_SIZE;
    return opts?.whole || short ? fresh : withLoadedPages(resource.get(galleryListCacheKey(filter, query)), fresh);
  }, { force: opts?.force, afterPending: opts?.whole });
  return pageResult(result);
}

export async function fetchGalleryNextPage(
  token: string, filter: GalleryFilter, query: string,
): Promise<ResourceResult<GalleryPage>> {
  const key = galleryListCacheKey(filter, query);
  const first = resource.inflight(key);
  if (first) return pageResult(await first);
  const entry = resource.get(key);
  if (!entry) return fetchGalleryPage(token, filter, query);
  if (!entry.page.hasMore) return { data: entry.page, error: null };
  const { next } = resource.state();
  const running = next.get(key);
  if (running?.lineage === entry.lineage) return running.task;
  const task = readNextPage(token, filter, query, entry.lineage);
  next.set(key, { lineage: entry.lineage, task });
  try { return await task; }
  finally { if (next.get(key)?.task === task) next.delete(key); }
}

async function readNextPage(
  token: string, filter: GalleryFilter, query: string, lineage: number,
): Promise<ResourceResult<GalleryPage>> {
  const key = galleryListCacheKey(filter, query);
  const isCurrent = resource.lease();
  const cursor = resource.get(key)?.nextCursor ?? null;
  const read = await readRows(token, filter, query, cursor)
    .then((response) => ({ response, failure: null }), (caught: unknown) => ({ response: null, failure: asError(caught) }));
  // A first page being read, or a pull waiting behind it, says first whether the rows this
  // page continues stay. None starts from here on: nothing below waits.
  for (let first; (first = resource.inflight(key) ?? resource.state().whole.get(key)); ) await first;
  if (!isCurrent()) return sessionChanged();
  // Those rows are gone, and with them this page, read or failed.
  if (resource.get(key)?.lineage !== lineage) return currentPage(key);
  if (!read.response) return { ...currentPage(key), error: read.failure };
  const { response } = read;
  // A cursor that did not move would read the same page forever.
  const more = response.next_cursor !== null && response.next_cursor !== cursor;
  resource.update(key, (current) => ({
    ...current,
    page: { items: mergeGalleryItems(current.page.items, keptRows(response), false), hasMore: more },
    nextCursor: more ? response.next_cursor : null,
  }));
  return currentPage(key);
}

function currentPage(key: string): ResourceResult<GalleryPage> {
  const entry = resource.get(key);
  return entry
    ? { data: entry.page, error: null }
    : { data: null, error: new Error("The Library page was replaced.") };
}

/** Warm All so Library can paint without a skeleton. */
export function prefetchGallery(token: string): void {
  void fetchGalleryPage(token, "all", "");
}
