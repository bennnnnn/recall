/** Shared pause/resume arithmetic for native physics animations. */

function clampProgress(progress: number): number {
  if (!Number.isFinite(progress)) return 0;
  return Math.max(0, Math.min(1, progress));
}

/**
 * A paused animation resumes at its current frame. A completed animation is
 * the one exception: pressing Play after it finishes starts a fresh replay.
 */
export function playbackStart(progress: number): number {
  const current = clampProgress(progress);
  return current >= 1 ? 0 : current;
}

/** Keep resumed playback at the same speed instead of replaying slowly. */
export function remainingPlaybackDuration(totalMs: number, start: number): number {
  const duration = Number.isFinite(totalMs) ? Math.max(0, totalMs) : 0;
  return Math.max(1, Math.round(duration * (1 - clampProgress(start))));
}

/**
 * The laps a looping figure has left after it was held (off screen) `elapsedMs` into a run
 * that first finished its current lap (`restMs`) and then went round `lapMs` at a time.
 * The lap it was in counts as run: it goes on from there when it is back.
 */
export function lapsLeftAfterHold(lapsLeft: number, elapsedMs: number, restMs: number, lapMs: number): number {
  if (!(elapsedMs > restMs) || !(lapMs > 0)) return lapsLeft;
  return Math.max(0, lapsLeft - (Math.floor((elapsedMs - restMs) / lapMs) + 1));
}

/** How many played-through figures are remembered, newest kept. */
const PLAYED_FIGURES_KEPT = 100;
const playedFigures = new Set<string>();

/**
 * A figure that played to its end, by its content: scrolled back into the list, or its
 * chat opened again, it shows its last frame with Play instead of playing all over again.
 */
export function rememberPlayedFigure(key: string): void {
  playedFigures.delete(key);
  playedFigures.add(key);
  if (playedFigures.size > PLAYED_FIGURES_KEPT) playedFigures.delete(playedFigures.values().next().value!);
}

export function playedThrough(key: string): boolean {
  return playedFigures.has(key);
}

/** The figures are the account's replies: sign-out forgets them (and tests start clean). */
export function clearPlayedFigures(): void {
  playedFigures.clear();
}
