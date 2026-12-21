/* eslint-disable react-hooks/immutability -- Reanimated shared values are mutated on the UI thread by design */
/**
 * Play, pause and replay for a figure that walks sampled motion
 * (`SimulationBlock`, `TrajectoryChart`): one UI-thread clock from 0 to 1.
 */
import { useCallback, useEffect, useState, type RefObject } from "react";
import type { HostInstance } from "react-native";
import {
  cancelAnimation,
  runOnJS,
  useSharedValue,
  withRepeat,
  withSequence,
  withTiming,
  type SharedValue,
} from "react-native-reanimated";

import { useRichBlockPlace } from "@/components/rich/useRichBlockPlace";
import {
  playbackStart,
  playedThrough,
  remainingPlaybackDuration,
  rememberPlayedFigure,
} from "@/lib/animationPlayback";
import { Motion, useReduceMotionSetting } from "@/lib/theme/motion";

/**
 * Laps a looping figure runs after the first, then it rests on Play. Looping for ever,
 * an orbit or a wave redrew its canvas every frame for as long as the chat stayed
 * mounted, seen or not: under Settings, or scrolled just out of view.
 */
export const LOOP_LAPS = 3;

type Options = {
  /** One pass, start to end, in ms. */
  duration: number;
  /** Whether anything moves at all; a still figure never plays. */
  animated: boolean;
  /** Start by itself — only once Reduce Motion is known to be off. */
  autoplay: boolean;
  /**
   * Go round again while playing, for periodic motion (an orbit, a spring),
   * instead of holding the end state. Never under Reduce Motion: a user who
   * asks for one pass gets one pass.
   */
  loop: boolean;
  /**
   * The content being shown. A recycled list cell can keep this hook's state
   * while showing a different figure, so a new key rewinds and stops.
   */
  resetKey: string;
  /**
   * Where the clock rests when it does not start by itself: at the start (the
   * default, a moving scene's first frame) or, for a figure that builds itself
   * (a staged scene), at the end, so Reduce Motion shows the finished picture.
   */
  restAtEnd?: boolean;
};

type Playback = {
  progress: SharedValue<number>;
  /** Whether it is meant to be moving: it holds still while off screen and goes on when back. */
  isPlaying: boolean;
  play: () => void;
  pause: () => void;
  /** The OS setting, `null` while it is still being read. */
  reduceMotion: boolean | null;
  /** Put on the figure's root view: the clock runs only while it is on screen. */
  placeRef: RefObject<HostInstance | null>;
};

/** Where the clock rests on a new figure, and whether it starts by itself once seen. */
function restingPlace(
  { animated, autoplay, restAtEnd = false, resetKey }: Options,
  reduceMotion: boolean | null,
): { start: number; autoplays: boolean } {
  const startsItself = animated && autoplay;
  // A figure played through before (a chat opened again, a row scrolled back into the
  // list) shows its last frame, with Play, instead of playing all over again.
  if (startsItself && reduceMotion === false && playedThrough(resetKey)) return { start: 1, autoplays: false };
  // `null` is "not known yet": starting on a guess and stopping a few frames
  // later is exactly the motion a Reduce Motion user asked not to see.
  if (startsItself && reduceMotion === false) return { start: 0, autoplays: true };
  // While the setting is unknown a built figure waits empty, rather than
  // show finished and then take itself apart to build again.
  return { start: restAtEnd && !(startsItself && reduceMotion === null) ? 1 : 0, autoplays: false };
}

export function usePlayback(options: Options): Playback {
  const { duration, animated, autoplay, loop, resetKey, restAtEnd = false } = options;
  const progress = useSharedValue(0);
  const reduceMotion = useReduceMotionSetting();
  // What is playing, by figure and setting: a new figure, or the setting changing, stops
  // it in the same render, before any frame of the old clock runs on.
  const figure = `${String(reduceMotion)}:${resetKey}`;
  const [playing, setPlaying] = useState<string | null>(null);
  const isPlaying = playing === figure;
  const place = useRichBlockPlace();
  const repeat = loop && reduceMotion === false;

  const markPlayed = useCallback(() => {
    rememberPlayedFigure(resetKey);
    setPlaying(null);
  }, [resetKey]);
  /** Moves the clock on from where it is, from the top when it played through. */
  const run = useCallback(() => {
    cancelAnimation(progress);
    const start = playbackStart(progress.value);
    progress.value = start;
    const easing = Motion.easing.linear;
    const rest = remainingPlaybackDuration(duration, start);
    if (repeat) {
      // Finish this lap from where it was paused, then go round from the top.
      progress.value = withSequence(
        withTiming(1, { duration: rest, easing }),
        withRepeat(
          withSequence(withTiming(0, { duration: 0 }), withTiming(1, { duration, easing })),
          LOOP_LAPS,
          false,
          (finished) => {
            if (finished) runOnJS(markPlayed)();
          },
        ),
      );
      return;
    }
    progress.value = withTiming(1, { duration: rest, easing }, (finished) => {
      if (finished) runOnJS(markPlayed)();
    });
  }, [duration, markPlayed, progress, repeat]);

  const play = useCallback(() => setPlaying(figure), [figure]);
  const pause = useCallback(() => {
    cancelAnimation(progress);
    setPlaying(null);
  }, [progress]);

  useEffect(() => {
    cancelAnimation(progress);
    const { start, autoplays } = restingPlace({ duration, animated, autoplay, loop, resetKey, restAtEnd }, reduceMotion);
    progress.value = start;
    setPlaying(autoplays ? figure : null);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- a new duration or loop goes on from where it is
  }, [animated, autoplay, figure, progress, restAtEnd]);

  // The UI thread draws only a figure someone can see: off screen, or under another
  // screen, the clock holds where it is and goes on from there when it is back.
  const moving = isPlaying && place.onScreen;
  useEffect(() => {
    if (!moving) return;
    run();
    return () => cancelAnimation(progress);
  }, [moving, progress, run]);

  return { progress, isPlaying, play, pause, reduceMotion, placeRef: place.ref };
}
