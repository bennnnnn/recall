import { api } from "@/lib/api";
import type { AttachmentIndexRow } from "@/features/attachments/api";

/** The most ids one status read names (the server's `STATUS_IDS_MAX`). */
const BATCH_MAX = 50;

type Waiter = { id: string; resolve: (row: AttachmentIndexRow | null) => void; reject: (error: unknown) => void };

/** The statuses asked for in this tick, by the token they go out with. */
const queued = new Map<string, Waiter[]>();

/**
 * A file's indexing status, read with every other status asked for in the same tick in one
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
      // Every poller started by one render asks within the same tick.
      void Promise.resolve().then(() => flush(token));
    }
    waiters.push({ id: attachmentId, resolve, reject });
  });
}

async function flush(token: string): Promise<void> {
  const waiters = queued.get(token) ?? [];
  queued.delete(token);
  const ids = [...new Set(waiters.map((waiter) => waiter.id))];
  for (let start = 0; start < ids.length; start += BATCH_MAX) {
    const batch = ids.slice(start, start + BATCH_MAX);
    const asking = waiters.filter((waiter) => batch.includes(waiter.id));
    try {
      const rows = await readBatch(token, batch);
      for (const waiter of asking) waiter.resolve(rows.get(waiter.id) ?? null);
    } catch (error) {
      for (const waiter of asking) waiter.reject(error);
    }
  }
}

async function readBatch(token: string, ids: string[]): Promise<Map<string, AttachmentIndexRow>> {
  const { statuses } = await api.getAttachmentStatuses(token, ids);
  return new Map(statuses.map((row) => [row.id, row]));
}
