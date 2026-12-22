/** How often the player reports its status; the end of a clip shows within this. */
export const PLAYBACK_STATUS_MS = 100;
/** The backstop poll for a missed end event (at 50 ms it woke the app 40 times a second). */
export const PLAYBACK_POLL_MS = 500;

/**
 * A player that stops this close to its clip's end has finished it: some never report
 * `didJustFinish`, nor reach the duration exactly. One that stops earlier was paused (a call
 * came in, another app took the audio): the rest of the clip is still to play.
 */
const END_SLACK_S = 0.5;

export function playbackStatusFinished(status: {
  didJustFinish?: boolean;
  currentTime?: number;
  duration?: number;
  playing?: boolean;
  sawPlaying?: boolean;
}): boolean {
  if (status.didJustFinish) return true;
  const duration = status.duration ?? 0;
  const current = status.currentTime ?? 0;
  if (status.sawPlaying && status.playing === false) return duration <= 0 || current >= duration - END_SLACK_S;
  return duration > 0 && current >= duration - 0.04;
}
