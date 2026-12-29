/**
 * How loud Raylem's voice is, moment to moment, while a live talk call plays it: the face
 * swells with it and rests in its pauses (owner, 2026-12-18: "the face really reacts to
 * speech, quiet"). The server measures each clip and sends its levels with it; `followClip`
 * says the one being heard, by the player's own clock, and the face (`LiveTalkOrb.tsx`)
 * listens. A clip with no levels leaves the face still: it never moves by itself. One call
 * plays at a time, so one channel.
 */

type Listener = (level: number) => void;

const listeners = new Set<Listener>();

/** Each level covers this much of the clip (`voice_levels.py`, `LEVEL_MS`). */
const LEVEL_MS = 50;
/** The player says where it is ten times a second; silent this long, the voice is stuck. */
const CLOCK_STALE_MS = 500;

/** The voice's level now, 0 (quiet) to 1 (loud); 0 when a clip ends or stops. */
export function sayLiveVoiceLevel(level: number): void {
  for (const listener of listeners) listener(level);
}

/** Hears every level said from now on; the returned function stops it. */
export function onLiveVoiceLevel(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

type ClipFollower = {
  /** Where the player says it is, and whether it is playing. */
  at: (seconds: number, playing: boolean) => void;
  stop: () => void;
};

/** Says a clip's levels (0 to 100) as they are heard, from the player's last word on where it is. */
export function followClip(levels: readonly number[], now: () => number = Date.now): ClipFollower {
  let clock: { seconds: number; said: number } | null = null;
  const timer = levels.length === 0 ? undefined : setInterval(() => {
    const since = clock ? now() - clock.said : CLOCK_STALE_MS;
    const index = clock ? Math.floor((clock.seconds * 1000 + since) / LEVEL_MS) : 0;
    sayLiveVoiceLevel(since < CLOCK_STALE_MS ? (levels[index] ?? 0) / 100 : 0);
  }, LEVEL_MS);
  return {
    at: (seconds, playing) => {
      clock = playing ? { seconds, said: now() } : null;
    },
    stop: () => {
      clearInterval(timer);
      sayLiveVoiceLevel(0);
    },
  };
}
