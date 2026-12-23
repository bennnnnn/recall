import type { Message } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { MESSAGE_PAGE_SIZE } from "@/features/chat/model/constants";
import { mergeLocalAttachmentUris } from "@/features/chat/model/messageMerge";
import { sleep } from "@/lib/scheduleTimeout";

/**
 * A turn the server took (it sent `start`) keeps running when the connection
 * drops: the server finishes and saves it, and a deploy saves what it had. The
 * phone reloads the chat until that reply lands instead of offering a second
 * send of the same message.
 */
export const DROPPED_TURN_POLL_MS = 2_000;
/**
 * Each wait is spread by this much either way: a deploy closes every socket at
 * once, and phones that polled on the same beat would arrive together.
 */
const POLL_JITTER = 0.25;
/**
 * Rows a poll reads: the dropped turn and the exchange before it. The full page is
 * read once, when the reply has landed (code-health audit NET-14).
 */
export const DROPPED_TURN_PROBE_ROWS = 4;
/**
 * A dropped socket: the server is still writing the reply. Six polls on the one schedule
 * (`duplicateTurnPollMs`: 2, 3, 4.5, 6.75, 10 and 15 s) follow it about 41 s, past the 30 s that
 * fifteen polls 2 s apart did, with six reads instead of fifteen (network audit 2026-12-05).
 */
export const DROPPED_TURN_POLLS = 6;
/**
 * Polls the server refused with a `Retry-After` (a deploy's 503s) count apart from those: each
 * waits as long as it asks, and a turn saved after a minute of 503s is still found (review of
 * the network audit: the six polls ran out at about 40 s; fifteen once lasted about 80 s).
 */
export const REFUSED_POLLS_MAX = 15;
/**
 * The longest a reply the server says is still being written is followed: the server's running
 * claim lasts 15 minutes (`CLAIM_RUNNING_TTL_SECONDS`), but a machine that died while the reply
 * saved can leave it answering "processing" for a day (review of #3190).
 */
export const PROCESSING_FOLLOW_MAX_MS = 15 * 60_000;
/** One foreground budget for every transport. A slow turn can settle in the background. */
export const SSE_DROPPED_TURN_POLLS = DROPPED_TURN_POLLS;
export const DUPLICATE_TURN_POLLS = DROPPED_TURN_POLLS;
const DUPLICATE_TURN_POLL_MAX_MS = 15_000;

/**
 * The wait before poll `poll` (from 0) of every followed turn (a dropped socket or stream, a
 * `duplicate`, a chat opened mid-reply): 2 s, growing by half each time to 15 s. A short reply
 * lands at the first or second poll; a long one is not read every 2 s while it is written.
 */
export function duplicateTurnPollMs(poll: number): number {
  return Math.min(DROPPED_TURN_POLL_MS * 1.5 ** poll, DUPLICATE_TURN_POLL_MAX_MS);
}

/**
 * A chat opened (or read again) while its turn still runs on the server: the user left it
 * mid-reply, and a dropped connection is no Stop. Its newest row is then the user's own,
 * saved within this long, and its reply is followed as a dropped turn's is.
 */
export const OPENED_TURN_RECENT_MS = 2 * 60_000;
/** A reopened turn has the same foreground deadline. */
export const OPENED_TURN_POLLS = DROPPED_TURN_POLLS;

const SERVER_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * The user's message whose reply may still be coming in a page just read: the newest row,
 * the user's, saved (a server id) within `OPENED_TURN_RECENT_MS` of `now`; else null.
 */
export function awaitedReplyOf(messages: readonly Message[], now: number): string | null {
  const newest = messages.at(-1);
  if (!newest || newest.role !== "user" || !SERVER_ID.test(newest.id)) return null;
  const sentAt = Date.parse(newest.created_at);
  // Ages on the phone's clock against the server's: one far behind counted every question of
  // the last hour as recent (review of #2838), so a row from that far ahead is not.
  const age = now - sentAt;
  if (!Number.isFinite(sentAt) || age > OPENED_TURN_RECENT_MS || age < -OPENED_TURN_RECENT_MS) return null;
  return newest.id;
}

/** answered: the reply is saved. saved: the message is, its reply not yet. missing: neither. */
type DroppedTurnState = "answered" | "saved" | "missing" | "processing";
type TurnStatus = Awaited<ReturnType<typeof import("@/lib/api").api.turnStatus>>;

/** A status response may finish only the named turn, even if the thread changed meanwhile. */
export function matchedTurn(status: TurnStatus, clientId: string): Message[] | null {
  const user = status.messages.find((row) => row.role === "user" && row.client_message_id === clientId);
  const reply = status.messages.find((row) => row.role === "assistant" && row.client_message_id === clientId);
  return user && reply ? [user, reply] : null;
}

/** Replace just the two local rows. Later turns and previously loaded pages stay in place. */
export function mergeSavedTurn(previous: Message[], rows: Message[], streaming: boolean): Message[] {
  const [user, reply] = rows;
  const id = user.client_message_id;
  const belongs = (row: Message) => row.client_message_id === id || row.id === user.id || row.id === reply.id;
  const index = previous.findIndex(belongs);
  if (index < 0) return previous;
  const old = previous.filter(belongs);
  const saved = mergeLocalAttachmentUris(old, rows).map((row) => {
    const prior = old.find((item) => item.role === row.role);
    return prior ? { ...row, renderKey: prior.renderKey ?? prior.id } : row;
  });
  const rest = previous.slice(index).filter((row) => !belongs(row) && !(streaming && row.id === "streaming"));
  return [...previous.slice(0, index), ...saved, ...rest];
}

export type DroppedTurnResult = {
  /** "unknown" when delivery could not be established, including an unknown server claim. */
  state: DroppedTurnState | "unknown" | "gone";
  page: Message[] | null;
  questionSaved?: boolean;
};

/** The turn's question among `rows`, saved by the server (its own id, the send's client id). */
export function savedQuestion(rows: readonly Message[], clientId: string): boolean {
  return rows.some((row) => row.role === "user" && row.client_message_id === clientId && SERVER_ID.test(row.id));
}

/** The server rows the phone shows already: everything from before the dropped turn. */
export function knownServerIds(messages: Message[]): Set<string> {
  return new Set(messages.filter((message) => SERVER_ID.test(message.id)).map((m) => m.id));
}

/** Where the dropped turn stands in the chat's newest page. */
export function droppedTurnState(page: Message[], known: ReadonlySet<string>, awaiting?: string): DroppedTurnState {
  if (awaiting) {
    const index = page.findIndex((m) => m.id === awaiting && m.role === "user");
    if (index < 0) return "missing";
    const next = page[index + 1];
    return next?.role === "assistant" && !next.client_message_id && !known.has(next.id) ? "answered" : "saved";
  }
  return "missing";
}

/**
 * The newest page in place of the turn's local bubbles; older pages already
 * loaded stay, and so does what was sent after the turn (below its streaming
 * row), which the server has not seen yet.
 */
export function mergeReconciledPage(previous: Message[], page: Message[]): Message[] {
  if (page.length === 2 && page[0].client_message_id && page[0].client_message_id === page[1].client_message_id) {
    return mergeSavedTurn(previous, page, true);
  }
  const pageIds = new Set(page.map((message) => message.id));
  const firstShared = previous.findIndex((message) => pageIds.has(message.id));
  const older = firstShared > 0 ? previous.slice(0, firstShared) : [];
  const turnEnd = previous.findIndex((message) => message.id === "streaming");
  const later = turnEnd < 0 ? [] : previous.slice(turnEnd + 1).filter((message) => !pageIds.has(message.id));
  return [...older, ...mergeLocalAttachmentUris(previous, page), ...later];
}

/**
 * The server released the turn's claim with nothing saved: it refused the turn (busy, quota,
 * consent). Only a read after the claim was seen (the stream's `start` or `duplicate`, or a read
 * that said "processing": the turn's ledger, turnStatusRead.ts) can tell; the server answers
 * "failed" only with the question's row, and "unknown" with no rows and no claim. A question
 * any read held saved is never refused (a replica behind answers "unknown"): `refusable` is the
 * ledger's claim seen and question never seen. Every reader of a turn's status (the dropped
 * send, the restored send, the pending reply) decides by this.
 */
export function refusedAfterClaim(refusable: boolean, status: TurnStatus, clientId: string): boolean {
  return refusable && status.state === "unknown" && !status.messages.some((row) => row.client_message_id === clientId);
}

/** One poll's wait, somewhere in `baseMs` (by default `DROPPED_TURN_POLL_MS`) ± 25%. */
export function droppedTurnWaitMs(random: () => number = Math.random, baseMs = DROPPED_TURN_POLL_MS): number {
  return Math.round(baseMs * (1 - POLL_JITTER + 2 * POLL_JITTER * random()));
}

/**
 * The wait a refused poll's `Retry-After` asks for (a 503 says 5 s, a 429 60 s), spread
 * up to 25% past it so the phones a deploy or an outage refused together come back
 * apart; 0 for any other failure. They used to poll again at 2 s through the outage.
 */
function askedWaitMs(error: unknown, random: () => number): number {
  const asked = error instanceof ApiRequestError ? error.retryAfterMs : null;
  return asked ? Math.round(asked * (1 + POLL_JITTER * random())) : 0;
}

/**
 * Reload until the turn is answered or the polls run out; null once
 * `stillWaiting` says the wait was abandoned (Stop, a new turn, another chat).
 * A poll reads the newest few rows; the answered turn is settled with a full
 * page, which reaches the rows the phone still shows under local ids.
 */
export async function pollDroppedTurn({
  fetchPage,
  target,
  awaiting,
  known,
  stillWaiting,
  polls = DROPPED_TURN_POLLS,
  pollMs = duplicateTurnPollMs,
  wait = sleep,
  random = Math.random,
}: {
  /** The turn's own status read; `refusable`, whether a later "unknown" is a refusal (the turn's
   * ledger: its claim seen, its question never). */
  target?: { clientId: string; read: () => Promise<TurnStatus>; refusable: () => boolean };
  awaiting?: string;
  fetchPage: (limit: number) => Promise<Message[]>;
  known: ReadonlySet<string>;
  stillWaiting: () => boolean;
  polls?: number;
  /** The wait before each poll (from 0), spread by ±25%. */
  pollMs?: (poll: number) => number;
  wait?: (ms: number, minimum?: number) => Promise<void>;
  random?: () => number;
}): Promise<DroppedTurnResult | null> {
  let last: DroppedTurnResult = { state: "unknown", page: null };
  let asked = 0;
  let refused = 0;
  for (let poll = 0; poll < polls; poll += 1) {
    const delay = droppedTurnWaitMs(random, pollMs(poll));
    if (asked) await wait(Math.max(delay, asked), asked);
    else await wait(delay);
    asked = 0;
    if (!stillWaiting()) return null;
    try {
      if (target) {
        const status = await target.read();
        if (!stillWaiting()) return null;
        const page = matchedTurn(status, target.clientId);
        if (page) return { state: "answered", page };
        const questionSaved = status.messages.some((row) => row.role === "user" && row.client_message_id === target.clientId);
        if (status.state === "cancelled" || (questionSaved && status.state === "failed")) return { state: "saved", page: null };
        if (questionSaved || status.state === "processing") last = { state: "processing", page: null, questionSaved };
        else if (refusedAfterClaim(target.refusable(), status, target.clientId)) return { state: "missing", page: null };
        continue;
      }
      const probe = await fetchPage(DROPPED_TURN_PROBE_ROWS);
      if (!stillWaiting()) return null;
      const state = droppedTurnState(probe, known, awaiting);
      if (state === "answered") {
        const page = await fetchPage(MESSAGE_PAGE_SIZE);
        if (!stillWaiting()) return null;
        if (awaiting && droppedTurnState(page, known, awaiting) !== "answered") continue;
        return { state, page };
      }
      last = { state, page: null };
    } catch (error) {
      // The network that dropped the socket may be coming back; poll again, when the server asks.
      asked = askedWaitMs(error, random);
      // A poll the server asked to wait out is not one of the turn's.
      if (asked && refused < REFUSED_POLLS_MAX) {
        refused += 1;
        poll -= 1;
      }
    }
  }
  return last;
}
