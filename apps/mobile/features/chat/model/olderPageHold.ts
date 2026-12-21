import type { Message } from "@/lib/api";
import { MESSAGE_PAGE_SIZE } from "@/features/chat/model/constants";
import { keyOf, unsettledRows, WINDOW_SIZE } from "@/features/chat/model/historyWindow";
import { IMAGE_GEN_PENDING_ASSISTANT_ID } from "@/features/images/model/imageGenMessages";

/**
 * When "Load earlier" reads its page (perf audit 2026-12-20; review of #3166).
 *
 * The thread keeps at most `WINDOW_SIZE` rows, but it can't be trimmed past a row the server
 * doesn't hold yet (a reply streaming, a stopped one waiting for its `done`, a picture being
 * made, a sent message with no saved reply): its newest rows can't be read back. An older page
 * read then grows the thread, and the trim that follows the save takes the page away again.
 * So a page that would take the thread past the window waits for the thread to settle.
 *
 * The page waited for is read by itself only while the list's top, the "Load earlier" row, is
 * on screen (`topSeen`): the reader waits there for it. Read with the reader gone down to the
 * reply, the page would take the place of the newest rows (the window keeps the oldest when a
 * page is read above it), the reply they watched save among them. So then the hold just ends,
 * and "Load earlier" shows again for a fresh tap (review of #3166, round 7).
 *
 * State: a phase, `idle` or `held`, and `stalled`: the rows (by id) the hold has given up
 * waiting for, "" when none.
 * - `idle`: no page waits. A tap reads at once unless rows other than the stalled ones are
 *   unsettled and the page would take the thread past the window: then it is `held`.
 * - `held`: one page waits, the list showing its loading state. It is let go when every row but
 *   the stalled ones is settled and no trim is pending: read if the top is seen. A later tap
 *   changes nothing.
 * - `stalled` rows: unsettled rows that went `HELD_PAGE_WAIT_MS` with no change while none was
 *   live (a failed send, a stopped reply never confirmed, a failed picture kept for retry).
 *   They are never waited for again: a page waits only for the rows above them, so the
 *   button is never dead twice for one row. Each is forgotten once it is no longer unsettled
 *   (saved, or gone), and all of them on `drop`.
 *
 * Events and what they do (every one but `drop` first forgets `stalled` rows that settled):
 * - `tap` (Load earlier): idle reads, or holds as above; held stays held.
 * - `rows` (the thread changed: rows settle, the trim is done, a stream grows, other rows come):
 *   held goes idle once only stalled rows are unsettled and no trim is pending, reading if the
 *   top is seen, else stays held; idle stays idle.
 * - `stalled` (the hook's timer: no change to the unsettled rows, content included, for
 *   `HELD_PAGE_WAIT_MS`, never while a row is live: `streaming`, or a picture being made):
 *   held, with rows still waited for, takes all the unsettled rows as stalled and goes idle,
 *   reading if the top is seen; otherwise nothing.
 * - `drop` (another view, or a window opened around a hit): idle, nothing stalled, reading
 *   nothing: the page was asked for above rows no longer shown.
 */
export type OlderHold = { phase: "idle" | "held"; stalled: string };

/** What the hold reads off the thread. */
export type HeldRows = {
  /** The unsettled rows, by id: "" when the server holds every row. */
  key: string;
  /** An older page would take the thread past the window. */
  overflows: boolean;
  /** The live end is about to be trimmed back to the window (`useBoundLiveEnd`). */
  trimPending: boolean;
};

export type OlderHoldEvent =
  | { type: "tap"; rows: HeldRows }
  /** `topSeen`: the list's "Load earlier" row is on screen now. */
  | { type: "rows" | "stalled"; rows: HeldRows; topSeen: boolean }
  | { type: "drop" };

/** The next state, and whether the older page is read now. */
type OlderHoldStep = { hold: OlderHold; read: boolean };

export const HOLD_IDLE: OlderHold = Object.freeze({ phase: "idle", stalled: "" });

/** The longest the unsettled rows may go unchanged, none live, before a held page is read. */
export const HELD_PAGE_WAIT_MS = 12_000;

const idsOf = (key: string): string[] => (key === "" ? [] : key.split(" "));

/** The stalled rows still unsettled: one saved, or gone, is forgotten. */
function stillStalled(stalled: string, key: string): string {
  const unsettled = new Set(idsOf(key));
  return idsOf(stalled).filter((rowId) => unsettled.has(rowId)).join(" ");
}

/** The unsettled rows a page waits for: all but the stalled ones. */
function waitedFor(key: string, stalled: string): string {
  const given = new Set(idsOf(stalled));
  return idsOf(key).filter((rowId) => !given.has(rowId)).join(" ");
}

export function stepOlderHold(hold: OlderHold, event: OlderHoldEvent): OlderHoldStep {
  if (event.type === "drop") return { hold: HOLD_IDLE, read: false };
  const { rows } = event;
  const stalled = stillStalled(hold.stalled, rows.key);
  const waiting = waitedFor(rows.key, stalled);
  const idle = { phase: "idle" as const, stalled };
  const held = { phase: "held" as const, stalled };
  if (hold.phase === "idle") {
    if (event.type !== "tap") return { hold: idle, read: false };
    return waiting !== "" && rows.overflows ? { hold: held, read: false } : { hold: idle, read: true };
  }
  if (event.type === "tap") return { hold: held, read: false };
  if (event.type === "rows" && waiting === "" && !rows.trimPending) return { hold: idle, read: event.topSeen };
  if (event.type === "stalled" && waiting !== "") return { hold: { phase: "idle", stalled: rows.key }, read: event.topSeen };
  return { hold: held, read: false };
}

/** A row still being made: a reply streaming, or a picture. It settles by itself, never stalls. */
function isLiveRow(message: Message): boolean {
  return message.id === "streaming" || message.id === IMAGE_GEN_PENDING_ASSISTANT_ID;
}

/** What the hold reads off the thread, and what its stall timer watches. */
export function readHeldRows(messages: Message[], trimPending: boolean): HeldRows & { live: boolean; progress: string } {
  const unsettled = unsettledRows(messages);
  return {
    key: keyOf(unsettled),
    overflows: messages.length + MESSAGE_PAGE_SIZE > WINDOW_SIZE,
    trimPending,
    live: unsettled.some(isLiveRow),
    // Any change to the unsettled rows, a stream's words included, is progress.
    progress: unsettled.map((message) => `${message.id}:${message.content.length}`).join(" "),
  };
}
