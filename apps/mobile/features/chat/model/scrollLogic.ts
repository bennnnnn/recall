import { WS_FOLLOW_UPS_WAIT_MS } from "@/features/chat/model/wsConnect";
import type { Message } from "@/lib/api";

const SCROLL_HIDE_AT_BOTTOM = 64;
const SCROLL_SHOW_MIN_AWAY = 280;
const SCROLL_SHOW_VIEWPORT_RATIO = 0.28;

export function getScrollThresholds(options: {
  viewportHeight: number;
  windowHeight: number;
  listBottomPad: number;
}): { hideAtBottom: number; showWhenAway: number } {
  const viewport = options.viewportHeight || options.windowHeight * 0.55;
  const hideAtBottom = Math.max(
    SCROLL_HIDE_AT_BOTTOM,
    options.listBottomPad * 0.2,
  );
  const showWhenAway = Math.max(
    SCROLL_SHOW_MIN_AWAY,
    viewport * SCROLL_SHOW_VIEWPORT_RATIO,
    options.listBottomPad * 0.55,
  );
  return { hideAtBottom, showWhenAway };
}

/**
 * Whether the list is at its bottom: within `hideAtBottom`, or not yet `showWhenAway` and at
 * the bottom before. That band keeps the arrow from flickering as a reply grows or the
 * keyboard moves. Where a reader's drag stops (`resolveSettledPlace`), `currentlyAtBottom`
 * is false only when the drag moved the list at least `hideAtBottom` up from where it took
 * it: a drag up of up to ~280 pt was pulled back down by the next growth (review of
 * 2026-12-20), and a still finger keeps the pin.
 */
export function resolveScrollAtBottom(options: {
  distanceFromBottom: number;
  hideAtBottom: number;
  showWhenAway: number;
  currentlyAtBottom: boolean;
}): boolean {
  if (options.distanceFromBottom <= options.hideAtBottom) return true;
  if (options.distanceFromBottom >= options.showWhenAway) return false;
  return options.currentlyAtBottom;
}

/**
 * Where the list stands once it settles. `dragStart`: where a reader's finger took it, for
 * a stop the reader made. Left a pin's reach above that, the reader chose to read and the
 * pin lets go. A finger that held a pinned list while the reply grew under it (by any
 * amount, a short thread included) chose nothing: the pin holds and pulls the list back
 * to the end (`pull`).
 */
export function resolveSettledPlace(options: {
  distanceFromBottom: number;
  hideAtBottom: number;
  showWhenAway: number;
  atBottom: boolean;
  offset: number;
  dragStart?: number;
}): { atBottom: boolean; pull: boolean } {
  const { distanceFromBottom, hideAtBottom, dragStart } = options;
  if (dragStart !== undefined && options.atBottom) {
    if (dragStart - options.offset < hideAtBottom) {
      return { atBottom: true, pull: distanceFromBottom > hideAtBottom };
    }
    return { atBottom: resolveScrollAtBottom({ ...options, currentlyAtBottom: false }), pull: false };
  }
  return { atBottom: resolveScrollAtBottom({ ...options, currentlyAtBottom: options.atBottom }), pull: false };
}

export function formatScrollAwayBadge(count: number): string | null {
  if (count <= 0) return null;
  return count > 9 ? "9+" : String(count);
}

/** Short threads fit the viewport — scrollToEnd would pin them to the composer. */
export function shouldScrollToEndWhenPinned(maxOffset: number): boolean {
  return maxOffset > 0;
}

/**
 * A short thread that was laid out from the bottom stays there with offset 0,
 * because the extra top pad is not scrollable. Once that pad is gone, pull a
 * leftover offset back to the header. A thread taller than the screen opens
 * on the latest message once, then the streaming pin takes over.
 */
export function resolveListAnchor(options: {
  contentHeight: number;
  viewportHeight: number;
  scrollOffset: number;
  atBottom: boolean;
  pinnedOverflow: boolean;
  /** The reader's finger or flick is moving the list: an overflow under it pins after. */
  readerMoving?: boolean;
}): { action: "top" | "end" | "none"; pinnedOverflow: boolean } {
  if (options.viewportHeight <= 0 || options.contentHeight <= 0) {
    return { action: "none", pinnedOverflow: options.pinnedOverflow };
  }
  const maxOffset = Math.max(0, options.contentHeight - options.viewportHeight);
  if (!shouldScrollToEndWhenPinned(maxOffset)) {
    return {
      action: options.scrollOffset > 1 ? "top" : "none",
      pinnedOverflow: false,
    };
  }
  if (options.pinnedOverflow || !options.atBottom || options.readerMoving) {
    // A thread that outgrew the screen under the reader's drag was scrolled mid-drag
    // (review of 2026-12-20); left unpinned, the next growth after it pins.
    return { action: "none", pinnedOverflow: options.pinnedOverflow };
  }
  return { action: "end", pinnedOverflow: true };
}

/**
 * A chat the reader opened has just shown its messages: another chat's, or the
 * open chat's arriving after its load. A new chat taking its id is not one: its
 * first message was already on screen, and the list must not blink under it.
 * Nothing opens while the open chat's own reply streams; a stream on screen
 * when another chat opens belongs to the chat left behind.
 */
export function opensChat(options: {
  previousChatId: string | null;
  chatId: string | null;
  previousCount: number;
  count: number;
  streamActive: boolean;
}): boolean {
  if (options.count === 0 || options.chatId === null) return false;
  if (options.chatId === options.previousChatId) return !options.streamActive && options.previousCount === 0;
  return !(options.previousChatId === null && options.previousCount > 0);
}

/** How long after the reader's tap rows that grow are the tap's (a quiz's result, an expanded card). */
export const TAP_GROWTH_MS = 1500;
/**
 * How long after its stream ends a reply still waits for its follow-up questions when their
 * event never comes (the connection dropped): the socket's own wait, and a little more.
 */
export const REPLY_SETTLE_MS = WS_FOLLOW_UPS_WAIT_MS + 2000;

/**
 * Whether the reply that just ended is still growing: its follow-up questions are owed (the
 * server sends one event for every saved reply, `[]` for none) or its photo is on its way. A
 * tap then (Copy, Listen, a tap that hides the keyboard) owns none of that growth. Once both
 * came, a tap's growth is the tap's: a quiz's Check right after a reply stays where it was
 * tapped (it waited a fixed 12 s before).
 */
export function replySettling(last: Message | undefined, now: number, streamEndedAt: number): boolean {
  if (last?.role !== "assistant") return false;
  if (last.photo_pending_until !== undefined && now < last.photo_pending_until) return true;
  return last.related_prompts == null && now - streamEndedAt < REPLY_SETTLE_MS;
}
/** A finger that lifts farther than this from where it landed dragged the list; it did not tap. */
const TAP_SLOP = 10;

/** The reader's last tap in the thread: when, and how many messages there were. */
export type ReaderTap = { at: number; messages: number };

type Point = { x: number; y: number };

/** Whether a touch that landed at `start` and lifted at `end` was a tap, not a swipe either way. */
export function isTap(start: Point, end: Point): boolean {
  return Math.abs(end.x - start.x) <= TAP_SLOP && Math.abs(end.y - start.y) <= TAP_SLOP;
}

/**
 * Rows that grow just after the reader tapped in the thread, with no message added since and
 * no reply streaming, grew from that tap: the list leaves what they tapped where it is and
 * lets the growth run on below. Followed to the end, a quiz's Check pushed its options up
 * about 175 pt, the picked one under the header on an iPhone SE (QA walk, 2026-12-02).
 * A tap that sends a message, or a reply streaming, is followed as ever.
 */
export function grewFromReaderTap(options: {
  tap: ReaderTap | null;
  now: number;
  messages: number;
  streaming: boolean;
}): boolean {
  const { tap } = options;
  if (!tap || options.streaming || options.messages !== tap.messages) return false;
  return options.now - tap.at <= TAP_GROWTH_MS;
}
