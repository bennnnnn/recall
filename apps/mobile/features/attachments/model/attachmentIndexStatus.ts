import NetInfo from "@react-native-community/netinfo";

import { getSessionGeneration } from "@/lib/auth/session";
import { reportFailure } from "@/lib/sentry";
import { isNetworkOffline } from "@/lib/network/status";
import type { SettledStatus } from "@/features/attachments/model/attachmentStatusFile";
import { forgetQueuedStatusReads, readAttachmentStatus } from "@/features/attachments/model/attachmentStatusBatch";

export type AttachmentIndexStatus = {
  indexed: boolean;
  failed: boolean;
  /** The name it was uploaded with, once the server has answered; a sent message links only the file. */
  fileName?: string | null;
};

export const INDEX_READY: AttachmentIndexStatus = Object.freeze({ indexed: true, failed: false });
export const INDEX_PENDING: AttachmentIndexStatus = Object.freeze({ indexed: false, failed: false });
const INDEX_FAILED: AttachmentIndexStatus = Object.freeze({ indexed: false, failed: true });

const FIRST_POLL_DELAY_MS = 2000;
const MAX_POLL_DELAY_MS = 15_000;
const POLL_BACKOFF = 1.5;
/** Match jobs.py `_JOB_DONE_CLAIM_TTL_SECONDS` (300s) plus one poll slack. */
export const INDEX_POLL_MAX_MS = 360_000;
/**
 * An attachment older than this has had its indexing job run (or give up),
 * so its first answer is final. Well past INDEX_POLL_MAX_MS so a phone clock
 * that runs a few minutes ahead never fails a fresh upload.
 */
const INDEX_SETTLED_AGE_MS = 15 * 60_000;

/** One status per attachment, however many rows show it or remount. */
type Poller = {
  id: string;
  token: string;
  status: AttachmentIndexStatus;
  settled: boolean;
  /** Its settled status is in the settled file: a later mount reads it there. */
  kept: boolean;
  startedAt: number | null;
  /** A read past the deadline threw and was asked again: the next one past it is the last. */
  lateRetry: boolean;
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

function settledByAge(createdAt: string | undefined): boolean {
  const created = createdAt ? Date.parse(createdAt) : Number.NaN;
  return Number.isFinite(created) && Date.now() - created >= INDEX_SETTLED_AGE_MS;
}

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
  if (prev.indexed === status.indexed && prev.failed === status.failed && prev.fileName === fileName) return;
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

function schedule(poller: Poller): void {
  // Offline, the next reconnect resumes it; with nothing on screen, the next mount does.
  if (!waiting(poller) || offline) return;
  poller.timer = setTimeout(() => {
    poller.timer = undefined;
    void poll(poller);
  }, poller.delay);
  poller.delay = Math.min(MAX_POLL_DELAY_MS, poller.delay * POLL_BACKOFF);
}

/** Publish the status an earlier run settled. False when there is none: the server is asked. */
async function publishKept(poller: Poller): Promise<boolean> {
  const session = generation;
  const kept = (await settledStatuses(poller.token)).get(poller.id);
  // Signed out meanwhile: this poller is gone with its session.
  if (session !== generation || pollers.get(poller.id) !== poller) return true;
  if (!kept) return false;
  publish(poller, kept, true);
  poller.kept = true;
  forgetIfUnshown(poller);
  watchNetwork();
  return true;
}

/** The status read left the file out: the account no longer has it. */
const goneFile = new Error("attachment gone");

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
  let answered = false;
  try {
    // Read with every other status asked for this tick, in one request.
    const row = await readAttachmentStatus(poller.token, poller.id);
    if (session !== generation || pollers.get(poller.id) !== poller) return;
    if (row === null) throw goneFile;
    answered = true;
    const fileName = row.original_filename?.trim() || null;
    const named = (status: AttachmentIndexStatus) => (fileName ? { ...status, fileName } : status);
    if (row.indexed !== false) publish(poller, named(INDEX_READY), true);
    // A file with no extractable text stays unindexed forever: one answer is enough.
    else if (settledByAge(row.created_at)) publish(poller, named(INDEX_FAILED), true);
    else publish(poller, named(poller.status));
    if (poller.settled) void keepSettled(poller);
  } catch (error) {
    // Gone (deleted, or an upload the server threw away: the status read left it out): nothing
    // will index it, so it shows no indexing line, as an image does. Taken for pending, it read "Indexing…" for six
    // minutes, then "Couldn't index", and again on every launch.
    if (session === generation && error === goneFile) {
      publish(poller, INDEX_READY, true);
      void keepSettled(poller);
    }
    // Any other failure is still pending; the backoff spaces out the next try.
  } finally {
    poller.inFlight = false;
  }
  if (session !== generation || poller.settled) return void watchNetwork();
  // Past the deadline the file failed, but one read that threw there (a timeout, a 5xx, the one
  // ask of a row back after a long time away) is asked once more first; a server that keeps
  // failing still ends it (review of #3166).
  if (Date.now() - poller.startedAt >= INDEX_POLL_MAX_MS) {
    if (answered || poller.lateRetry) {
      publish(poller, INDEX_FAILED, true);
      return void watchNetwork();
    }
    poller.lateRetry = true;
  }
  schedule(poller);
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
    if (wasOffline && !offline) pollers.forEach(resume);
  });
}

export function readAttachmentIndexStatus(attachmentId: string): AttachmentIndexStatus {
  return current().get(attachmentId)?.status ?? INDEX_PENDING;
}

export function subscribeAttachmentIndexStatus(
  attachmentId: string,
  token: string,
  listener: () => void,
): () => void {
  const map = current();
  let poller = map.get(attachmentId);
  if (!poller) {
    poller = {
      id: attachmentId, token, status: INDEX_PENDING, settled: false, kept: false, startedAt: null,
      lateRetry: false, delay: FIRST_POLL_DELAY_MS, timer: undefined, inFlight: false, listeners: new Set(),
    };
    map.set(attachmentId, poller);
  }
  const subscribed = poller;
  subscribed.token = token;
  subscribed.listeners.add(listener);
  watchNetwork();
  resume(subscribed);
  return () => {
    subscribed.listeners.delete(listener);
    if (!subscribed.listeners.size) {
      pause(subscribed);
      // A status still waiting keeps its poll's start and backoff, paused, and one that ran
      // out of time keeps its failure: a remount (a recycled row, a chat opened again) went
      // on from a fresh deadline (perf audit 2026-12-20). Only one in the settled file, or one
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
