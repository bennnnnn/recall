/**
 * The connection's outages, numbered, and when each read was sent against them: a read counts as
 * the one the API's return asks for only when it was sent after the last loss. A read sent before
 * the loss and landing after it, even in the same millisecond, predates it (review of #3190).
 * Pure: no React Native, so model code and its tests can ask it.
 */

/** Outages this run; a foreground read and a link event can share the same clock tick. */
let outage = 0;
/** When the connection check last failed (0: not in this run). */
let lostAt = 0;
/** The outage the API last came back from; none yet. */
let backFrom = -1;

/** The connection check failed: a new outage begins. */
export function beginOutage(): void {
  outage++;
  lostAt = Date.now();
}

/** The API answered again after the current outage. */
export function noteBack(): void {
  backFrom = outage;
}

/** When the connection was last lost. */
export function connectionLostAt(): number {
  return lostAt;
}

/**
 * The API came back since the connection was last lost: a screen that was covered then (its
 * reconnect read never ran, or was dropped) reads on its return.
 */
export function backSinceLost(): boolean {
  return backFrom === outage;
}

/** When a read was sent: its time, and the outage it was sent in (`readStamp`, taken at the send). */
export type ReadStamp = { at: number; outage: number };

/** The stamp of a read sent now. */
export function readStamp(): ReadStamp {
  return { at: Date.now(), outage };
}

/**
 * The stamp of a read known only by a time (a kept page's, a list's own record): it counts as
 * sent after the last loss only when strictly later than it.
 */
export function stampAt(at: number): ReadStamp {
  return { at, outage: at > lostAt ? outage : outage - 1 };
}

/** The read was sent since the connection was last lost. */
export function sentSinceLost(stamp: ReadStamp | undefined): boolean {
  return !!stamp && stamp.at >= lostAt && stamp.outage === outage;
}

/** A list read at `readAt` (its cache's time, or the screen's own record) was sent since the loss. */
export function readSinceLost(readAt: number | undefined): boolean {
  return readAt !== undefined && sentSinceLost(stampAt(readAt));
}

/** A run with no outage yet: each test starts from it, as an app run does. */
export function resetOutagesForTest(): void {
  outage = 0;
  lostAt = 0;
  backFrom = -1;
}
