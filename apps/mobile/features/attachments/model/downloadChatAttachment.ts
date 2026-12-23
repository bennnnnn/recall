import { copyAsync, deleteAsync, getInfoAsync, moveAsync } from "expo-file-system/legacy";
import { createValueStore } from "@/lib/listenerSet";
import { randomUUID } from "expo-crypto";
import * as MediaLibrary from "expo-media-library";

import { downloadAttachmentFile } from "@/features/attachments/model/fetchAttachmentBytes";
import { getSessionGeneration, SessionChangedError } from "@/lib/auth/session";
import { recallAttachmentPath } from "@/features/attachments/model/attachmentUri";
import { apiPath } from "@/lib/api/path";
import { attachmentSessionGuard } from "@/features/attachments/model/attachmentSession";
import {
  attachmentFilePath,
  listAttachmentFiles,
  listRecallAttachmentFiles,
  partialFilePath,
  safeFileName,
  sweepAttachmentFiles,
} from "@/features/attachments/model/attachmentFileStore";
import { contentTypeForFileName } from "@/features/attachments/model/gallery";
import { newShareFile } from "@/lib/accountFiles";
import { shareLocalFile, shareOneAtATime } from "@/lib/share/file";

/** One native download, shared by every screen that asked for the same URL. */
type Download = {
  uri: string;
  promise: Promise<string>;
  /** Callers still waiting; the last one to leave cancels the transfer. */
  waiters: number;
  controller: AbortController;
  progress: ReturnType<typeof createValueStore<number | null>>;
  /** A Retry replaced it with a fresh download: its waiters move to that one. */
  superseded?: boolean;
};

const localFileCache = new Map<string, string>();
const downloadsInFlight = new Map<string, Download>();
/** Files this run wrote, reused or is writing → their URL. The sweep and sign-out spare them. */
const cachedFiles = new Map<string, string>();
const downloadRevisions = new Map<string, number>();
/** Retry asked for fresh bytes: the copy on disk may be the unreadable one. */
const refetch = new Set<string>();
let cacheGeneration: number | null = null;
let cacheRevision = 0;
const recent = new Map<string, number>();
const readers = new Map<string, number>();
/**
 * Files a sweep is deleting → that delete, settled. A reader arriving after the sweep chose a file
 * waits for it to go and downloads afresh, never takes a path about to vanish (review of #3191).
 */
const evicting = new Map<string, Promise<void>>();
let sweeping = false;
let sweepPending = false;

function scopeCacheToSession(): void {
  if (cacheGeneration === getSessionGeneration()) return;
  localFileCache.clear();
  recent.clear();
  readers.clear();
  for (const download of downloadsInFlight.values()) download.controller.abort();
  downloadsInFlight.clear();
  downloadRevisions.clear();
  cacheGeneration = getSessionGeneration();
  cacheRevision++;
}

/** Coalesce concurrent completions. Keep active readers and writers out of eviction. */
async function sweep(): Promise<void> {
  sweepPending = true;
  if (sweeping) return;
  sweeping = true;
  try {
    while (sweepPending) {
      sweepPending = false;
      const revision = cacheRevision;
      const busy = (path: string) => {
        const uri = cachedFiles.get(path);
        return revision !== cacheRevision || Boolean(uri && (readers.has(uri) || downloadsInFlight.has(uri)));
      };
      await sweepAttachmentFiles(busy, Date.now(), recent, (path) => {
        if (revision !== cacheRevision) return;
        const uri = cachedFiles.get(path);
        if (uri && localFileCache.get(uri) === path) localFileCache.delete(uri);
        cachedFiles.delete(path);
        recent.delete(path);
      }, markEvicting);
    }
  } finally {
    sweeping = false;
  }
}

function markEvicting(path: string, deleted: Promise<unknown>): void {
  // Failed or done, the delete is over (the sweep logs a failure).
  const settled = Promise.allSettled([deleted]).then(() => undefined);
  evicting.set(path, settled);
  void settled.then(() => {
    if (evicting.get(path) === settled) evicting.delete(path);
  });
}

function hold(uri: string, signal: AbortSignal): void {
  const revision = cacheRevision;
  readers.set(uri, (readers.get(uri) ?? 0) + 1);
  signal.addEventListener("abort", () => {
    if (revision !== cacheRevision) return;
    const left = (readers.get(uri) ?? 1) - 1;
    if (left) readers.set(uri, left);
    else {
      readers.delete(uri);
      void sweep();
    }
  }, { once: true });
}

function abortError(): Error {
  const error = new Error("Download canceled");
  error.name = "AbortError";
  return error;
}

export function getCachedAttachmentFile(uri: string): string | null {
  scopeCacheToSession();
  const path = localFileCache.get(uri);
  if (!path || evicting.has(path)) return null;
  recent.set(path, Date.now());
  return path;
}

/** Force Retry to fetch fresh bytes instead of reusing an unreadable cache file. */
export function invalidateCachedAttachmentFile(uri: string): void {
  dropCachedFile(uri, true);
}

/**
 * Forget `uri`'s copy and stop its download. `replaced`: a Retry fetches it afresh, and the
 * download's waiters (a Share) wait for that one; a deleted file's waiters fail instead.
 */
function dropCachedFile(uri: string, replaced: boolean): void {
  localFileCache.delete(uri);
  const running = downloadsInFlight.get(uri);
  if (running) {
    running.superseded = replaced;
    running.controller.abort();
  }
  downloadsInFlight.delete(uri);
  downloadRevisions.set(uri, (downloadRevisions.get(uri) ?? 0) + 1);
  refetch.add(uri);
}

/** A successful Library delete also removes its full-size and thumbnail files. */
export async function removeCachedAttachmentFiles(attachmentId: string): Promise<void> {
  scopeCacheToSession();
  const isThisFile = (uri: string) =>
    recallAttachmentPath(uri)?.split("?")[0] === apiPath`/attachments/${attachmentId}/file`;
  const remembered = [...cachedFiles].filter(([, uri]) => isThisFile(uri)).map(([path]) => path);
  for (const uri of new Set([...localFileCache.keys(), ...downloadsInFlight.keys(), ...cachedFiles.values()])) {
    if (isThisFile(uri)) dropCachedFile(uri, false);
  }
  const onDisk = await listRecallAttachmentFiles(attachmentId).catch(() => [] as string[]);
  await Promise.allSettled([...new Set([...remembered, ...onDisk])].map(async (path) => {
    await deleteAsync(path, { idempotent: true });
    cachedFiles.delete(path);
    recent.delete(path);
  }));
}

/** Test helper — drop cache references between cases. */
export function resetLocalAttachmentFileCache(): void {
  localFileCache.clear();
  recent.clear();
  readers.clear();
  for (const download of downloadsInFlight.values()) download.controller.abort();
  downloadsInFlight.clear();
  downloadRevisions.clear();
  cachedFiles.clear();
  refetch.clear();
  evicting.clear();
  cacheGeneration = getSessionGeneration();
  cacheRevision++;
}

/** Logout also removes this helper's att-* files left by earlier app runs. */
export async function clearLocalAttachmentFileCache(): Promise<void> {
  const remembered = new Set(cachedFiles.keys());
  resetLocalAttachmentFileCache();
  const paths = new Set([...remembered, ...(await listAttachmentFiles())]);
  await Promise.allSettled([...paths].map(async (path) => {
    // A new download may have started while directory enumeration was pending.
    if (cachedFiles.has(path)) return;
    if (!remembered.has(path)) {
      const info = await getInfoAsync(path);
      if (!info.exists || info.isDirectory) return;
    }
    await deleteAsync(path, { idempotent: true });
  }));
}

async function hasContent(path: string): Promise<boolean> {
  const info = await getInfoAsync(path).catch(() => null);
  return Boolean(info?.exists && !info.isDirectory && info.size > 0);
}

function remember(uri: string, path: string): string {
  recent.set(path, Date.now());
  localFileCache.set(uri, path);
  cachedFiles.set(path, uri);
  return path;
}

// Transfers use unique partials. Only publishing and rolling back a final path must serialize.
const publishing = new Map<string, Promise<void>>();

async function publishFile(dest: string, publish: () => Promise<string>): Promise<string> {
  const previous = publishing.get(dest) ?? Promise.resolve();
  const result = previous.then(publish);
  const done = Promise.allSettled([result]).then(() => undefined);
  publishing.set(dest, done);
  try {
    return await result;
  } finally {
    if (publishing.get(dest) === done) publishing.delete(dest);
  }
}

function startDownload(uri: string, token: string | null, fileName: string): Download {
  const requireCurrent = attachmentSessionGuard(token);
  const revision = cacheRevision;
  const uriRevision = downloadRevisions.get(uri) ?? 0;
  const requireCurrentDownload = () => {
    requireCurrent();
    if (revision !== cacheRevision) throw new SessionChangedError();
    if (uriRevision !== (downloadRevisions.get(uri) ?? 0)) {
      throw new Error("Attachment changed. Please try again.");
    }
  };
  const controller = new AbortController();
  const progress = createValueStore<number | null>(null);
  const promise = (async () => {
    const cached = localFileCache.get(uri);
    if (cached) {
      const deleting = evicting.get(cached);
      if (deleting) await deleting; // No wait otherwise, not even a tick.
      const exists = await hasContent(cached);
      requireCurrentDownload();
      if (exists) return remember(uri, cached);
      localFileCache.delete(uri);
      cachedFiles.delete(cached);
      recent.delete(cached);
    }
    const dest = await attachmentFilePath(uri, fileName);
    // Held while it is checked, as a partial is: a sweep another release starts meanwhile must
    // not delete an earlier run's file this read is about to reuse.
    const held = cachedFiles.has(dest);
    cachedFiles.set(dest, uri);
    // Waited for before anything is written here: the sweep's delete never lands on new bytes.
    const deleting = evicting.get(dest);
    if (deleting) await deleting;
    if (!refetch.has(uri) && await hasContent(dest)) {
      requireCurrentDownload();
      return remember(uri, dest);
    }
    if (!held) cachedFiles.delete(dest);
    const partial = partialFilePath(dest, randomUUID());
    cachedFiles.set(partial, uri);
    // A native download the wait gave up on (Cancel, a stall) may still write `partial`: it is
    // removed once that download settles, never before (review of #3190).
    let unsettled: Promise<void> | null = null;
    try {
      await downloadAttachmentFile(uri, partial, token, controller.signal, progress.set, (settled) => {
        unsettled = settled;
      });
      return await publishFile(dest, async () => {
        requireCurrentDownload();
        await deleteAsync(dest, { idempotent: true });
        requireCurrentDownload();
        await moveAsync({ from: partial, to: dest });
        try {
          requireCurrentDownload();
        } catch (error) {
          await removeCacheFile(dest);
          throw error;
        }
        refetch.delete(uri);
        cachedFiles.delete(partial);
        return remember(uri, dest);
      });
    } catch (error) {
      const clear = () => removeCacheFile(partial).finally(() => cachedFiles.delete(partial));
      const download = unsettled as Promise<void> | null; // Set inside the download's callback.
      if (download) void download.then(clear);
      else await clear();
      throw error;
    }
  })();
  return { uri, promise, waiters: 0, controller, progress };
}

/** Wait for a shared download; an aborted caller stops waiting, and the last one stops the transfer. */
function joinDownload(download: Download, signal?: AbortSignal): Promise<string> {
  // A caller without a signal waits for the entire transfer.
  download.waiters++;
  if (!signal) return download.promise;
  if (signal.aborted) {
    download.waiters--;
    return Promise.reject(abortError());
  }
  return new Promise<string>((resolve, reject) => {
    const leave = () => {
      download.waiters--;
      if (download.waiters === 0) {
        download.controller.abort();
        // The next viewer starts a new transfer instead of joining the canceled one.
        if (downloadsInFlight.get(download.uri) === download) downloadsInFlight.delete(download.uri);
      }
      reject(abortError());
    };
    signal.addEventListener("abort", leave, { once: true });
    download.promise.then(resolve, reject).finally(() => signal.removeEventListener("abort", leave));
  });
}

/**
 * The attachment as a local file, downloaded natively once and kept under a
 * name derived from its URL, so later views, shares and app runs reuse it.
 */
export async function ensureLocalAttachmentFile(options: {
  uri: string;
  token?: string | null;
  fileName?: string;
  /** Stop waiting (a closed viewer); the transfer stops when nobody else waits. */
  signal?: AbortSignal;
  onProgress?: (percent: number) => void;
}): Promise<string> {
  const { uri, token = null, fileName = "attachment.jpg", signal } = options;
  if (signal?.aborted) throw abortError();
  const requireCurrent = attachmentSessionGuard(token);
  if (uri.startsWith("file://") || uri.startsWith("content://")) return uri;
  if (!uri.startsWith("http://") && !uri.startsWith("https://")) {
    throw new Error("Could not open this attachment.");
  }
  scopeCacheToSession();
  if (signal) hold(uri, signal);
  // A Retry elsewhere (the photo stage's) replaces the download this caller waits on: it waits
  // for the fresh one instead of failing as if the connection had (a few times at most).
  for (let joins = 1; ; joins++) {
    const download = sharedDownload(uri, token, fileName);
    try {
      const local = await waitForDownload(download, signal, options.onProgress);
      requireCurrent();
      return local;
    } catch (error) {
      if (!download.superseded || signal?.aborted || joins >= MAX_DOWNLOAD_JOINS) throw error;
    }
  }
}

/** How many replaced downloads one caller follows before it reports the failure. */
const MAX_DOWNLOAD_JOINS = 3;

/** The download of `uri` under way, or a new one every later caller shares. */
function sharedDownload(uri: string, token: string | null, fileName: string): Download {
  const running = downloadsInFlight.get(uri);
  if (running) return running;
  const cached = localFileCache.get(uri);
  const started = startDownload(uri, token, fileName);
  downloadsInFlight.set(uri, started);
  void started.promise.catch(() => undefined).finally(() => {
    if (downloadsInFlight.get(uri) === started) {
      downloadsInFlight.delete(uri);
      // A new file on disk: the cache is bounded again.
      if (!cached || localFileCache.get(uri) !== cached) void sweep();
    }
  });
  return started;
}

/** Join `download`, reporting its percent to `onProgress` while this caller waits. */
async function waitForDownload(download: Download, signal?: AbortSignal, onProgress?: (percent: number) => void) {
  const { progress } = download;
  const notify = () => {
    const percent = progress.get();
    if (percent !== null && !signal?.aborted) onProgress?.(percent);
  };
  const stop = onProgress ? progress.subscribe(notify) : undefined;
  try {
    notify();
    return await joinDownload(download, signal);
  } finally {
    stop?.();
  }
}

/** Open the system share sheet for a local or remote attachment. */
export async function shareChatAttachment(options: {
  uri: string;
  token?: string | null;
  fileName?: string;
  signal?: AbortSignal;
  /** MIME type for Android's share targets; guessed from the file name when missing. */
  contentType?: string | null;
}): Promise<void> {
  return duringExport(options.signal, (signal) => shareFile({ ...options, signal }));
}

async function duringExport<T>(cancel: AbortSignal | undefined, run: (signal: AbortSignal) => Promise<T>) {
  if (cancel?.aborted) throw abortError();
  const controller = new AbortController();
  const stop = () => controller.abort();
  cancel?.addEventListener("abort", stop);
  try {
    return await run(controller.signal);
  } finally {
    cancel?.removeEventListener("abort", stop);
    stop();
  }
}

async function shareFile(options: Parameters<typeof shareChatAttachment>[0]) {
  const { uri, token = null, fileName = "attachment.jpg", contentType } = options;
  const requireCurrent = attachmentSessionGuard(token);
  const safeName = safeFileName(fileName, `recall-${Date.now()}.jpg`);
  const localUri = await ensureLocalAttachmentFile({ uri, token, fileName: safeName, signal: options.signal });
  requireCurrent();

  const mimeType = contentType?.split(";")[0]?.trim() || contentTypeForFileName(safeName);
  const name = sharedFileName(fileName) ?? safeName;
  const shared = await sharedCopy(localUri, name);
  try {
    requireCurrent();
    if (options.signal?.aborted) throw abortError();
  } catch (error) {
    // Signed out during the copy: the copy is that account's file.
    if (shared.folder) await discardShareFolder(shared.folder);
    throw error;
  }
  await shareLocalFile(shared.uri, { title: name, mimeType });
}

/** A file name holds 255 bytes; a shared one keeps to this many, in UTF-8. */
const SHARED_NAME_MAX_BYTES = 200;

function utf8Length(char: string): number {
  const code = char.codePointAt(0) ?? 0;
  return code < 0x80 ? 1 : code < 0x800 ? 2 : code < 0x10000 ? 3 : 4;
}

/**
 * The name a file goes out under: its own, with only what a file name cannot hold replaced.
 * A long one is cut before its extension, by whole characters, so it keeps its type and fits
 * (124 Amharic letters are 364 bytes). `null` when nothing of it is left.
 */
function sharedFileName(fileName: string): string | null {
  const cleaned = Array.from(fileName, (char) => (char.charCodeAt(0) < 32 || '\\/:*?"<>|'.includes(char) ? "_" : char))
    .join("")
    .trim();
  if (!cleaned || /^\.+$/.test(cleaned)) return null;
  const extension = cleaned.match(/.\.[a-zA-Z0-9]{1,12}$/)?.[0].slice(1) ?? "";
  let room = SHARED_NAME_MAX_BYTES - extension.length;
  const stem: string[] = [];
  for (const char of cleaned.slice(0, cleaned.length - extension.length)) {
    room -= utf8Length(char);
    if (room < 0) break;
    stem.push(char);
  }
  return `${stem.join("")}${extension}`;
}

/** The shared copy, and the folder it is in; none when the cached file goes as it is. */
type SharedCopy = { uri: string; folder: string | null };

/**
 * The cached download under its own name ("report.xlsx"), in a folder of its own: shared as
 * the cache names it, the app it went to showed "att-6cc2e003043008e6-e3b0c442-report.xlsx"
 * (S23, 2026-11-07). A copy that cannot be made shares the cached file as before.
 */
async function sharedCopy(localUri: string, name: string): Promise<SharedCopy> {
  if (!localUri.startsWith("file://")) return { uri: localUri, folder: null };
  let folder: string | null = null;
  try {
    const target = await newShareFile(name);
    folder = target.folder;
    await copyAsync({ from: localUri, to: target.file });
    return { uri: target.file, folder };
  } catch (error) {
    console.warn("[share] named copy failed; sharing the cached file", error instanceof Error ? error.name : typeof error);
    if (folder) await discardShareFolder(folder);
    return { uri: localUri, folder: null };
  }
}

/** A cache file a failed or obsolete download leaves: removed, and a failure only noted (the
 * launch sweep removes what is left). */
async function removeCacheFile(path: string): Promise<void> {
  await deleteAsync(path, { idempotent: true }).catch((error: unknown) =>
    console.warn("[attachments] could not delete a cache file", error instanceof Error ? error.name : typeof error));
}

async function discardShareFolder(folder: string): Promise<void> {
  await deleteAsync(folder, { idempotent: true }).catch((error: unknown) =>
    console.warn("[share] could not delete a share folder", error instanceof Error ? error.name : typeof error));
}

/**
 * Save an image to the device photo library. Falls back to the share sheet
 * when the library permission is denied (user can still Save Image there).
 */
export async function saveChatAttachmentToLibrary(options: {
  uri: string;
  token?: string | null;
  fileName?: string;
  signal?: AbortSignal;
}): Promise<"saved" | "shared"> {
  return duringExport(options.signal, (signal) => saveFile({ ...options, signal }));
}

async function saveFile(options: Parameters<typeof saveChatAttachmentToLibrary>[0]): Promise<"saved" | "shared"> {
  const { uri, token = null, fileName = "image.jpg" } = options;
  const requireCurrent = attachmentSessionGuard(token);
  const localUri = await ensureLocalAttachmentFile({ uri, token, fileName, signal: options.signal });
  requireCurrent();

  let granted = false;
  try {
    granted = (await MediaLibrary.requestPermissionsAsync(true)).granted;
  } catch {
    // Missing Photos support still allows exporting through the share sheet.
  }
  requireCurrent();
  if (options.signal?.aborted) throw abortError();
  if (granted) {
    try {
      await MediaLibrary.Asset.create(localUri);
      requireCurrent();
      return "saved";
    } catch {
      requireCurrent();
    }
  }
  // A share sheet, like every other: one at a time.
  await shareOneAtATime(() => shareChatAttachment({ uri: localUri, token, fileName, signal: options.signal }));
  return "shared";
}

/** Share sheet export (PDF / generic attachments). */
export async function downloadChatAttachment(options: {
  uri: string;
  token?: string | null;
  fileName?: string;
  signal?: AbortSignal;
}): Promise<void> {
  await shareChatAttachment(options);
}
