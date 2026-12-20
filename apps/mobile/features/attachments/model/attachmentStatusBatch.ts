import { api } from "@/lib/api";
import type { AttachmentIndexRow } from "@/features/attachments/api";

/** The most ids one status read names (the server's `STATUS_IDS_MAX`). */
export const STATUS_BATCH_MAX = 50;

type Waiter = { id: string; resolve: (row: AttachmentIndexRow | null) => void; reject: (error: unknown) => void };

/**
 * How long the first ask waits for the rest. Not a microtask: after the first answer each poller
 * arms its own timer, and on React Native every timer is its own task, so a microtask would send
 * one read per file on every later poll. The timers one answer armed fire within a few ms.
 */
const GATHER_MS = 25;

/** The statuses asked for in this window, by the token they go out with. */
let session = 0;
const queued = new Map<string, Waiter[]>();

/**
 * A file's indexing status, read with every other status asked for within `GATHER_MS` in one
 * request (`GET /attachments/status`): a chat page with three documents sent three
 * `GET /attachments/{id}/url`, each presigning a link the phone threw away (network audit
 * 2026-12-05). Null when the account no longer has the file.
 */
export function readAttachmentStatus(token: string, attachmentId: string): Promise<AttachmentIndexRow | null> {
  return new Promise((resolve, reject) => {
    let waiters = queued.get(token);
    if (!waiters) {
      waiters = [];
      queued.set(token, waiters);
      setTimeout(() => {
        if (queued.get(token) === waiters) void flush(token);
      }, GATHER_MS);
    }
    waiters.push({ id: attachmentId, resolve, reject });
  });
}

async function flush(token: string): Promise<void> {
  const owner = session;
  const waiters = queued.get(token) ?? [];
  queued.delete(token);
  // The server answers a file under its lower-case id, and leaves out an id that names no file
  // (one it cannot read included), so one bad id fails no other file.
  const idOf = (waiter: Waiter) => waiter.id.toLowerCase();
  const ids = [...new Set(waiters.map(idOf))];
  for (let start = 0; start < ids.length; start += STATUS_BATCH_MAX) {
    const batch = new Set(ids.slice(start, start + STATUS_BATCH_MAX));
    const asking = waiters.filter((waiter) => batch.has(idOf(waiter)));
    try {
      if (owner !== session) throw new Error("Attachment tracking ended");
      const rows = await readBatch(token, [...batch]);
      for (const waiter of asking) waiter.resolve(rows.get(idOf(waiter)) ?? null);
    } catch (error) {
      for (const waiter of asking) waiter.reject(error);
    }
  }
}

async function readBatch(token: string, ids: string[]): Promise<Map<string, AttachmentIndexRow>> {
  const { statuses } = await api.getAttachmentStatuses(token, ids);
  return new Map(statuses.map((row) => [row.id.toLowerCase(), row]));
}

/** Sign-out must not dispatch reads still being gathered under the outgoing token. */
export function forgetQueuedStatusReads(): void {
  session++;
  for (const group of queued.values()) {
    for (const waiter of group) waiter.reject(new Error("Attachment tracking ended"));
  }
  queued.clear();
}
