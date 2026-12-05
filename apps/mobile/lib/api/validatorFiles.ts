import {
  cacheDirectory,
  deleteAsync,
  getInfoAsync,
  makeDirectoryAsync,
  readAsStringAsync,
  readDirectoryAsync,
  writeAsStringAsync,
} from "expo-file-system/legacy";

import { reportFailure } from "@/lib/sentry";

/**
 * The bodies `requestRevalidated` read with an ETag, kept on disk with their validator, so the
 * first read of a list after a launch sends `If-None-Match` and an unchanged list is a 304 (network
 * audit 2026-12-05: every cold start downloaded the to-do list, the drawer's chats and each
 * reopened chat's page whole, though the phone had them). One file per path, each naming the
 * account and the path it was read for: another account's, or a path whose name collided, reads
 * as none. The body is the server's own, as it came; the screens' copies stay theirs.
 */
export type HeldValidator = { etag: string; data: unknown };

type StoredValidator = HeldValidator & { account: string; path: string };

const DIR = `${cacheDirectory ?? ""}revalidated/`;
/** The newest this many paths, none older than 30 days. */
const MAX_FILES = 60;
const MAX_AGE_MS = 30 * 24 * 60 * 60_000;

let swept = false;
let writes: Promise<void> = Promise.resolve();
/** Raised by a sign-out: a write queued before it lands nowhere. */
let clearRevision = 0;

/** FNV-1a: a short, stable file name for a path (the file says its path, so a collision is safe). */
function fileName(path: string): string {
  let hash = 0x811c9dc5;
  for (let i = 0; i < path.length; i += 1) {
    hash ^= path.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return `${hash.toString(16)}-${path.length}.json`;
}

function queue(change: () => Promise<void>): Promise<void> {
  writes = writes.then(change).catch((error: unknown) => reportFailure("validator_file", error));
  return writes;
}

/** This folder made, once: the first write of a run, or the first after a sign-out. */
async function ensureDir(): Promise<void> {
  if (!(await getInfoAsync(DIR)).exists) await makeDirectoryAsync(DIR, { intermediates: true });
}

/** The body and ETag this account last read at `path`, or null. */
export async function readHeldValidator(account: string, path: string): Promise<HeldValidator | null> {
  if (!cacheDirectory) return null;
  const file = `${DIR}${fileName(path)}`;
  try {
    await writes;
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

/** Keep `held` for `path` (null: forget it, the server sent no ETag). Best effort, off the read's path. */
export function writeHeldValidator(account: string, path: string, held: HeldValidator | null): void {
  if (!cacheDirectory) return;
  const revision = clearRevision;
  const file = `${DIR}${fileName(path)}`;
  if (!swept) {
    swept = true;
    void sweepHeldValidators();
  }
  void queue(async () => {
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
  return queue(async () => {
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
  });
}

/** Sign-out: every account's validators and bodies go. */
export function clearHeldValidators(): Promise<void> {
  clearRevision += 1;
  if (!cacheDirectory) return Promise.resolve();
  return queue(() => deleteAsync(DIR, { idempotent: true }));
}
