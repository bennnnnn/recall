import NetInfo from "@react-native-community/netinfo";

import type { AttachmentIndexStatus } from "@/features/attachments/model/attachmentErrors";
import { getSessionGeneration } from "@/lib/auth/session";
import { reportFailure } from "@/lib/sentry";
import { isNetworkOffline } from "@/lib/network/status";
import type { SettledStatus } from "@/features/attachments/model/attachmentStatusFile";
import { forgetQueuedStatusReads, readAttachmentStatus } from "@/features/attachments/model/attachmentStatusBatch";

export const INDEX_READY: AttachmentIndexStatus = Object.freeze({ indexed: true, failed: false });
export const INDEX_PENDING: AttachmentIndexStatus = Object.freeze({ indexed: false, failed: false });
const INDEX_FAILED: AttachmentIndexStatus = Object.freeze({ indexed: false, failed: true });

const FIRST_POLL_DELAY_MS = 2000;
const MAX_POLL_DELAY_MS = 15_000;
const POLL_BACKOFF = 1.5;
/** A first run's reading, the job's claim (300 s) plus one poll's slack: past it the poller asks
 * less often, and stops asking only when its requests fail. */
export const INDEX_POLL_MAX_MS = 360_000;
/** A retried job can take over an hour; until the server says ready or failed, ask each minute. */
export const LATE_POLL_DELAY_MS = 60_000;
/** Late reads that fail in a row before the poller pauses: a deploy's restart is outlasted. */
export const LATE_FAILURES_BEFORE_PAUSE = 3;
/** A failed index run is replayed by the server's hourly pass: a row shown again past this asks
 * once more, a recycled row before it does not. */
export const FAILED_RECHECK_MS = 3_600_000;
/** One status per attachment, however many rows show it or remount. */
type Poller = {
  id: string;
  attachmentId: string;
  token: string;
  status: AttachmentIndexStatus;
  settled: boolean;
  /** Its settled status is in the settled file: a later mount reads it there. */
  kept: boolean;
  startedAt: number | null;
  /** Reads past the deadline that threw in a row: LATE_FAILURES_BEFORE_PAUSE of them pause it. */
  lateFailures: number;
  delay: number;
  timer: ReturnType<typeof setTimeout> | undefined;
  inFlight: boolean;
  listeners: Set<() => void>;
};

const pollers = new Map<string, Poller>();
let generation: number | null = null;
/** The statuses earlier runs settled (`attachmentStatusFile.ts`), read once per sign-in session. */
let settledLoad: { session: number; writing?: boolean; statuses: Promise<Map<string, SettledStatus>> } | null = null;
/** The file layer loads expo-file-system: only the first status a run shows needs it. */
const statusFile = () => import("@/features/attachments/model/attachmentStatusFile");
let offline = false;
let stopWatchingNetwork: (() => void) | null = null;

/** Another account's statuses (and timers) go with the session that read them. */
function current(): Map<string, Poller> {
  const session = getSessionGeneration();
  if (generation !== session) {
    clearAttachmentTracking();
    generation = session;
  }
  return pollers;
}

function waiting(poller: Poller): boolean {
  return !poller.settled && poller.listeners.size > 0;
}

function pause(poller: Poller): void {
  if (poller.timer !== undefined) clearTimeout(poller.timer);
  poller.timer = undefined;
}

function publish(poller: Poller, status: AttachmentIndexStatus, settled = false): void {
  poller.settled = settled;
  // A name once known stays with every later status.
  const fileName = status.fileName ?? poller.status.fileName;
  const prev = poller.status;
  if (prev.indexed === status.indexed && prev.failed === status.failed && prev.fileName === fileName &&
      prev.checking === status.checking && prev.partial === status.partial && prev.missing === status.missing &&
      prev.pagesRead === status.pagesRead && prev.totalPages === status.totalPages) return;
  poller.status = fileName ? { ...status, fileName } : status;
  poller.listeners.forEach((listener) => listener());
}

function settledStatuses(token: string): Promise<Map<string, SettledStatus>> {
  const session = getSessionGeneration();
  if (settledLoad?.session !== session) {
    const statuses = statusFile().then((file) => file.readSettledStatuses(token));
    settledLoad = { session, statuses: statuses.catch(() => new Map<string, SettledStatus>()) };
  }
  return settledLoad.statuses;
}

/**
 * A status no row shows goes when it holds nothing a remount needs: one in the settled file (a
 * later mount reads it there), or one that never asked the server (offline from its mount: no
 * deadline or backoff to keep; review of #3166). Asked when the last row unmounts and when a
 * status is kept, which may come after (a row gone while its first poll was out).
 */
function forgetIfUnshown(poller: Poller): void {
  const unstarted = poller.startedAt === null && !poller.inFlight;
  if ((poller.kept || unstarted) && poller.listeners.size === 0 && pollers.get(poller.id) === poller) pollers.delete(poller.id);
}

/** The server's final word on a file: later runs show it without asking. */
async function keepSettled(poller: Poller): Promise<void> {
  poller.kept = true;
  const session = getSessionGeneration();
  const statuses = await settledStatuses(poller.token);
  if (session !== getSessionGeneration()) return;
  const { indexed, failed, fileName } = poller.status;
  statuses.delete(poller.id);
  statuses.set(poller.id, { indexed, failed, fileName });
  forgetIfUnshown(poller);
  // All waiters of a batch resume together. Serialize their final map just once.
  const owner = settledLoad;
  if (!owner || owner.writing) return;
  owner.writing = true;
  await statusFile().then((file) => {
    if (owner !== settledLoad || session !== getSessionGeneration()) return;
    owner.writing = false;
    return file.writeSettledStatuses(poller.token, statuses);
  }).catch((error: unknown) => {
    owner.writing = false;
    reportFailure("durable_file", error);
  });
}

function resume(poller: Poller): void {
  if (waiting(poller) && poller.timer === undefined && !poller.inFlight) void poll(poller);
}

function schedule(poller: Poller, late = false): void {
  // Offline, the next reconnect resumes it; with nothing on screen, the next mount does.
  if (!waiting(poller) || offline) return;
  poller.timer = setTimeout(() => {
    poller.timer = undefined;
    void poll(poller);
  }, late ? LATE_POLL_DELAY_MS : poller.delay);
  if (!late) poller.delay = Math.min(MAX_POLL_DELAY_MS, poller.delay * POLL_BACKOFF);
}

/** Publish the status an earlier run settled. False when there is none: the server is asked. */
async function publishKept(poller: Poller): Promise<boolean> {
  const session = generation;
  const kept = (await settledStatuses(poller.token)).get(poller.id);
  // Signed out meanwhile: this poller is gone with its session.
  if (session !== generation || pollers.get(poller.id) !== poller) return true;
  // Only an indexed file is kept (``readStatus``).
  if (!kept) return false;
  publish(poller, kept, true);
  poller.kept = true;
  forgetIfUnshown(poller);
  watchNetwork();
  return true;
}

async function poll(poller: Poller): Promise<void> {
  if (!waiting(poller) || offline) return;
  const session = generation;
  poller.inFlight = true;
  if (poller.startedAt === null) {
    const done = await publishKept(poller).catch(() => false);
    if (done || !waiting(poller)) {
      poller.inFlight = false;
      // Its row left while the settled file was read: nothing was asked, nothing is kept.
      forgetIfUnshown(poller);
      return;
    }
  }
  poller.startedAt ??= Date.now();
  try {
    // Read with every other status asked for this tick, in one request.
    const row = await readAttachmentStatus(poller.token, poller.attachmentId);
    if (session !== generation || pollers.get(poller.id) !== poller) return;
    if (!row) {
      publish(poller, { ...INDEX_PENDING, missing: true }, true);
    } else {
      const fileName = row.original_filename?.trim() || undefined;
      if (row.state === "partial") {
        publish(poller, {
          indexed: true, failed: false, partial: true, fileName,
          pagesRead: row.pages_read, totalPages: row.total_pages,
        }, true);
      } else if (row.state === "failed") {
        publish(poller, { ...INDEX_FAILED, fileName }, true);
      } else if (row.indexed === true || row.state === "ready") {
        publish(poller, { ...INDEX_READY, fileName }, true);
        void keepSettled(poller);
      } else {
        publish(poller, { ...INDEX_PENDING, fileName });
      }
    }
  } catch (error) {
    // A failed status request says nothing about whether the server read the file. Nothing
    // cancels a status read: an AbortError is its own 30 s deadline, a failed read like any other.
    console.warn("[attachmentIndex] status read failed", error instanceof Error ? error.name : typeof error);
    if (session === generation && pollers.get(poller.id) === poller && !poller.status.failed) {
      publish(poller, { ...INDEX_PENDING, checking: true });
    }
  } finally {
    poller.inFlight = false;
  }
  if (session !== generation || poller.settled) return void watchNetwork();
  const late = Date.now() - (poller.startedAt ?? Date.now()) >= INDEX_POLL_MAX_MS;
  if (late && (poller.status.checking || poller.status.failed)) {
    // A read that threw there (a timeout, a 5xx, an API restarting for a deploy, the one ask of a
    // row back after a long time away) is asked again at the late pace (review of #3166).
    poller.lateFailures += 1;
    if (poller.lateFailures < LATE_FAILURES_BEFORE_PAUSE) return schedule(poller, true);
    // Its requests keep failing (an older API, the server down): pause until a reconnect or a
    // new subscription, without inventing a failure.
    poller.lateFailures = 0;
    poller.startedAt = null;
    poller.delay = FIRST_POLL_DELAY_MS;
    return;
  }
  poller.lateFailures = 0;
  // The server still reads it (a retried job): it says ready or failed in the end.
  schedule(poller, late);
}

/** Listen for reconnects only while some status is still waiting on the server. */
function watchNetwork(): void {
  const needed = [...pollers.values()].some(waiting);
  if (!needed) {
    stopWatchingNetwork?.();
    stopWatchingNetwork = null;
    offline = false;
    return;
  }
  if (stopWatchingNetwork) return;
  stopWatchingNetwork = NetInfo.addEventListener((state) => {
    const wasOffline = offline;
    offline = isNetworkOffline(state);
    if (wasOffline && !offline) pollers.forEach((poller) => {
      if (poller.settled) return;
      pause(poller);
      poller.startedAt = null;
      resume(poller);
    });
  });
}

// Deleting a chat retains Library files. A new message linking the same ID gets a
// fresh index, so neither an in-memory answer nor a persisted one can follow it.
function statusKey(attachmentId: string, messageId?: string): string {
  return messageId ? messageId + ":" + attachmentId : attachmentId;
}

export function readAttachmentIndexStatus(attachmentId: string, messageId?: string): AttachmentIndexStatus {
  return current().get(statusKey(attachmentId, messageId))?.status ?? INDEX_PENDING;
}

export function subscribeAttachmentIndexStatus(
  attachmentId: string,
  token: string,
  listener: () => void,
  messageId?: string,
): () => void {
  const id = statusKey(attachmentId, messageId);
  const map = current();
  let poller = map.get(id);
  if (!poller) {
    poller = {
      id, attachmentId, token, status: INDEX_PENDING, settled: false, kept: false, startedAt: null,
      lateFailures: 0, delay: FIRST_POLL_DELAY_MS, timer: undefined, inFlight: false, listeners: new Set(),
    };
    map.set(id, poller);
  }
  const subscribed = poller;
  subscribed.token = token;
  if (subscribed.settled && subscribed.status.failed && !subscribed.listeners.size &&
      Date.now() - (subscribed.startedAt ?? 0) >= FAILED_RECHECK_MS) {
    // Its failure stays on screen until the server says otherwise (review of #3191).
    subscribed.settled = false;
    subscribed.startedAt = null;
    subscribed.delay = FIRST_POLL_DELAY_MS;
  }
  subscribed.listeners.add(listener);
  watchNetwork();
  resume(subscribed);
  return () => {
    subscribed.listeners.delete(listener);
    if (!subscribed.listeners.size) {
      pause(subscribed);
      // A status still waiting keeps its poll's start and backoff, paused, and one the server
      // failed keeps its failure: a remount (a recycled row, a chat opened again) went on from
      // a fresh start (perf audit 2026-12-20). Only one in the settled file, or one
      // that never asked the server, goes (forgetIfUnshown); sign-out clears the rest.
      forgetIfUnshown(subscribed);
    }
    watchNetwork();
  };
}

/** How many files the session still tracks: what an unmount leaves behind, for tests. */
export function trackedAttachmentCountForTest(): number {
  return pollers.size;
}

/** End the session even when no row ever mounts again. */
export function clearAttachmentTracking(): void {
  pollers.forEach((poller) => {
    pause(poller);
    poller.listeners.clear();
    poller.token = "";
  });
  pollers.clear();
  generation = null;
  settledLoad = null;
  stopWatchingNetwork?.();
  stopWatchingNetwork = null;
  offline = false;
  forgetQueuedStatusReads();
}
