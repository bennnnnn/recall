import {
  cacheDirectory,
  deleteAsync,
  getInfoAsync,
  makeDirectoryAsync,
  readAsStringAsync,
  readDirectoryAsync,
  writeAsStringAsync,
} from "expo-file-system/legacy";

import { onAppEvent } from "@/lib/appEvents";
import { reportFailure } from "@/lib/sentry";

/**
 * The lists `requestRevalidated` read with an ETag, kept on disk with their validator, so the
 * first read of one after a launch sends `If-None-Match` and an unchanged list is a 304 (network
 * audit 2026-12-05: every cold start downloaded the to-do list, the drawer's chats and each
 * reopened chat's page whole, though the phone had them). Only those lists are kept: memory, the
 * profile and the signed-in devices stay in memory, as before. One file per path, each naming the
 * account and the path it was read for: another account's, or a path whose name collided, reads
 * as none. A deleted chat's page goes with it; sign-out takes them all.
 */
export type HeldValidator = { etag: string; data: unknown };

type StoredValidator = HeldValidator & { account: string; path: string };

const DIR = `${cacheDirectory ?? ""}revalidated/`;
/** The newest this many paths, none older than 30 days. */
const MAX_FILES = 60;
const MAX_AGE_MS = 30 * 24 * 60 * 60_000;

const CHAT_PAGE = /^\/chats\/([0-9a-f-]{36})\/messages(?:\?|$)/i;

/** The lists a launch reads again: the to-do list, the drawer's chats, a chat's newest page. */
function keptOnDisk(path: string): boolean {
  return path.startsWith("/todos/page") || /^\/chats(?:\?|$)/.test(path) || CHAT_PAGE.test(path);
}

let swept = false;
let following = false;
/** Each file's last change still running: a read waits only for its own file. */
const pending = new Map<string, Promise<void>>();
/** A sign-out's delete, or a deleted chat's: changes asked for after it wait for it. */
let clearing: Promise<void> = Promise.resolve();
/** Raised by a sign-out: a write asked for before it lands nowhere. */
let clearRevision = 0;
/** Raised by each chat delete; a deleted chat's mark, and Delete all's, say when it went. */
let deleteMark = 0;
const chatDeletedAt = new Map<string, number>();
let allDeletedAt = 0;

/**
 * Where the deletes stand, taken before a read goes out: its page is kept only if its chat was
 * not deleted while it was out (the answer would write the deleted chat's messages back).
 */
export function deletesSoFar(): number {
  return deleteMark;
}

function deletedSince(path: string, mark: number): boolean {
  const chat = CHAT_PAGE.exec(path)?.[1]?.toLowerCase();
  return chat !== undefined && (allDeletedAt > mark || (chatDeletedAt.get(chat) ?? 0) > mark);
}

function chatPrefix(chatId: string): string {
  return `chat-${chatId.toLowerCase()}-`;
}

/** FNV-1a: a short, stable file name for a path (the file says its path, so a collision is safe). */
function fileName(path: string): string {
  let hash = 0x811c9dc5;
  for (let i = 0; i < path.length; i += 1) {
    hash ^= path.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  // A chat's page is named by its chat, so the chat's delete finds it.
  const chat = CHAT_PAGE.exec(path)?.[1];
  return `${chat ? chatPrefix(chat) : ""}${hash.toString(16)}-${path.length}.json`;
}

function reported(change: Promise<void>): Promise<void> {
  return change.catch((error: unknown) => reportFailure("validator_file", error));
}

/** `change` to `file`, after its last change and any delete asked for before it. */
function change(file: string, run: () => Promise<void>): Promise<void> {
  const done = reported(Promise.all([pending.get(file), clearing]).then(run));
  pending.set(file, done);
  void done.then(() => {
    if (pending.get(file) === done) pending.delete(file);
  });
  return done;
}

/** Files of the folder, after every change asked for so far: `remove` says which go. */
function removeFiles(remove: (name: string) => boolean): Promise<void> {
  const before = [clearing, ...pending.values()];
  clearing = reported(Promise.all(before).then(async () => {
    if (!(await getInfoAsync(DIR)).exists) return;
    const names = await readDirectoryAsync(DIR);
    await Promise.allSettled(names.filter(remove).map((name) => deleteAsync(`${DIR}${name}`, { idempotent: true })));
  }));
  return clearing;
}

/** This folder made, once: the first write of a run, or the first after a sign-out. */
async function ensureDir(): Promise<void> {
  if (!(await getInfoAsync(DIR)).exists) await makeDirectoryAsync(DIR, { intermediates: true });
}

/** The body and ETag this account last read at `path`, or null. */
export async function readHeldValidator(account: string, path: string): Promise<HeldValidator | null> {
  if (!cacheDirectory || !keptOnDisk(path)) return null;
  followDeletes();
  const file = `${DIR}${fileName(path)}`;
  try {
    await Promise.all([pending.get(file), clearing]);
    const info = await getInfoAsync(file);
    if (!info.exists) return null;
    const stored = JSON.parse(await readAsStringAsync(file)) as Partial<StoredValidator>;
    if (stored.account !== account || stored.path !== path || typeof stored.etag !== "string") return null;
    return { etag: stored.etag, data: stored.data };
  } catch (error) {
    // Unreadable (the OS purged it mid-read, a torn write): this read downloads the body.
    reportFailure("validator_file", error);
    return null;
  }
}

/**
 * Keep `held` for `path` (null: forget it, the server sent no ETag), read from `deletesSoFar()`'s
 * `mark`. Best effort, off the read's path.
 */
export function writeHeldValidator(account: string, path: string, held: HeldValidator | null, mark = deleteMark): void {
  if (!cacheDirectory || !keptOnDisk(path) || deletedSince(path, mark)) return;
  followDeletes();
  const revision = clearRevision;
  const file = `${DIR}${fileName(path)}`;
  if (!swept) {
    swept = true;
    void sweepHeldValidators();
  }
  void change(file, async () => {
    if (revision !== clearRevision) return;
    if (!held) {
      await deleteAsync(file, { idempotent: true });
      return;
    }
    await ensureDir();
    const stored: StoredValidator = { account, path, ...held };
    await writeAsStringAsync(file, JSON.stringify(stored));
  });
}

/** Drop files past the age limit, then all but the newest `MAX_FILES`. */
export function sweepHeldValidators(now: number = Date.now()): Promise<void> {
  if (!cacheDirectory) return Promise.resolve();
  return reported((async () => {
    if (!(await getInfoAsync(DIR)).exists) return;
    const names = await readDirectoryAsync(DIR);
    const files = (await Promise.all(names.map(async (name) => {
      const file = `${DIR}${name}`;
      const info = await getInfoAsync(file);
      // Legacy file info reports seconds.
      return info.exists ? { file, modifiedAt: (info.modificationTime ?? 0) * 1000 } : null;
    }))).filter((entry): entry is { file: string; modifiedAt: number } => entry !== null)
      .sort((a, b) => b.modifiedAt - a.modifiedAt);
    const old = files.filter((entry, index) => index >= MAX_FILES || now - entry.modifiedAt > MAX_AGE_MS);
    await Promise.allSettled(old.map((entry) => deleteAsync(entry.file, { idempotent: true })));
  })());
}

/** Sign-out: every account's validators and bodies go, and no write asked for before it lands. */
export function clearHeldValidators(): Promise<void> {
  clearRevision += 1;
  chatDeletedAt.clear();
  allDeletedAt = 0;
  if (!cacheDirectory) return Promise.resolve();
  const before = [clearing, ...pending.values()];
  clearing = reported(Promise.all(before).then(() => deleteAsync(DIR, { idempotent: true })));
  return clearing;
}

/**
 * A deleted chat's page goes with it. "all" (Delete all chats) empties the folder: the list's
 * file has no chat in its name, and the to-do list's is read whole once more.
 */
function forgetDeletedChats(chatIds: readonly string[] | "all"): Promise<void> {
  deleteMark += 1;
  if (chatIds === "all") allDeletedAt = deleteMark;
  else for (const id of chatIds) chatDeletedAt.set(id.toLowerCase(), deleteMark);
  if (!cacheDirectory) return Promise.resolve();
  if (chatIds === "all") return removeFiles(() => true);
  const prefixes = chatIds.map(chatPrefix);
  return removeFiles((name) => prefixes.some((prefix) => name.startsWith(prefix)));
}

/** Chats deleted are followed from this run's first read or write (the store loads lazily). */
function followDeletes(): void {
  if (following) return;
  following = true;
  onAppEvent("chatsDeleted", ({ chatIds }) => void forgetDeletedChats(chatIds));
}
