/**
 * How loud Raylem's voice is, moment to moment, while a live talk call plays it: the face
 * swells with it and rests in its pauses (owner, 2026-12-18: "the face really reacts to
 * speech, quiet"). The player (`livePlayback.ts`) reads the samples it plays and says each
 * level here; the face (`LiveTalkOrb.tsx`) listens. One call plays at a time, so one channel.
 */

type Listener = (level: number) => void;

const listeners = new Set<Listener>();

/** Below this the voice is quiet: a pause, a breath, the clip's silent edges. */
const QUIET_DB = -45;
/** At this and above, the face is at its fullest. */
const LOUD_DB = -12;

/**
 * A run of samples (each −1 to 1) as a level from 0 (quiet) to 1 (loud), by its loudness in
 * decibels, the way an ear hears it, not by raw amplitude.
 */
export function voiceLevelOf(frames: readonly number[]): number {
  if (frames.length === 0) return 0;
  let sum = 0;
  for (const frame of frames) sum += frame * frame;
  const rms = Math.sqrt(sum / frames.length);
  if (rms <= 0) return 0;
  const db = 20 * Math.log10(rms);
  return Math.min(1, Math.max(0, (db - QUIET_DB) / (LOUD_DB - QUIET_DB)));
}

/** The voice's level now; 0 when a clip ends or stops. */
export function sayLiveVoiceLevel(level: number): void {
  for (const listener of listeners) listener(level);
}

/**
 * The level of the samples just played, said to whoever listens. Worked out only when
 * someone does: with Reduce Motion, or no face on screen, nothing reads it, and each clip
 * sends ten to forty runs of samples a second.
 */
export function sayLiveVoiceLevelOf(frames: readonly number[]): void {
  if (listeners.size === 0) return;
  sayLiveVoiceLevel(voiceLevelOf(frames));
}

/** Hears every level said from now on; the returned function stops it. */
export function onLiveVoiceLevel(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
