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
 * States:
 * - `idle`: no page waits. A tap reads at once unless the thread holds unsettled rows and the
 *   page would take it past the window: then it is `held`.
 * - `held`: one page waits, the list showing its loading state. It is read when the thread is
 *   settled and trimmed back to the window. A later tap changes nothing.
 * - `released`: the unsettled rows (by `key`) stalled: no change for `HELD_PAGE_WAIT_MS` while
 *   none was live. The held page was read, and taps for the same rows read at once, as before
 *   the hold existed, so the button is never dead.
 *
 * Events and what they do:
 * - `tap` (Load earlier): idle reads or holds as above; held stays held; released reads at once
 *   while the unsettled rows are the ones it released, else is idle's tap.
 * - `rows` (the thread changed: rows settle, the trim is done, a stream grows, the key
 *   changes): held reads once the rows are settled and no trim is pending, else stays held;
 *   released goes idle once its rows are no longer the unsettled ones (they settled, or others
 *   came); idle is unchanged.
 * - `stalled` (the hook's timer: no change to the unsettled rows, content included, for
 *   `HELD_PAGE_WAIT_MS`, never while a row is live: `streaming`, or a picture being made):
 *   held, with rows still unsettled, is released and reads; otherwise nothing.
 * - `drop` (another view, or a window opened around a hit): any state goes idle, reading
 *   nothing: the page was asked for above rows no longer shown.
 */
export type OlderHold = { phase: "idle" } | { phase: "held" } | { phase: "released"; key: string };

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
  | { type: "rows"; rows: HeldRows }
  | { type: "stalled"; rows: HeldRows }
  | { type: "drop" };

/** The next state, and whether the older page is read now. */
type OlderHoldStep = { hold: OlderHold; read: boolean };

export const HOLD_IDLE: OlderHold = Object.freeze({ phase: "idle" });

/** The longest the unsettled rows may go unchanged, none live, before a held page is read. */
export const HELD_PAGE_WAIT_MS = 12_000;

function tapFromIdle(rows: HeldRows): OlderHoldStep {
  const mustWait = rows.key !== "" && rows.overflows;
  return mustWait ? { hold: { phase: "held" }, read: false } : { hold: HOLD_IDLE, read: true };
}

export function stepOlderHold(hold: OlderHold, event: OlderHoldEvent): OlderHoldStep {
  if (event.type === "drop") return { hold: HOLD_IDLE, read: false };
  const { rows } = event;
  switch (hold.phase) {
    case "idle":
      return event.type === "tap" ? tapFromIdle(rows) : { hold, read: false };
    case "held":
      if (event.type === "rows" && rows.key === "" && !rows.trimPending) return { hold: HOLD_IDLE, read: true };
      if (event.type === "stalled" && rows.key !== "") return { hold: { phase: "released", key: rows.key }, read: true };
      return { hold, read: false };
    case "released":
      if (rows.key === hold.key) return { hold, read: event.type === "tap" };
      return event.type === "tap" ? tapFromIdle(rows) : { hold: HOLD_IDLE, read: false };
  }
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
