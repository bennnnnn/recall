/* eslint-disable react-hooks/immutability -- Reanimated shared values are mutated on the UI thread by design */
/**
 * Play, pause and replay for a figure that walks sampled motion
 * (`SimulationBlock`, `TrajectoryChart`): one UI-thread clock from 0 to 1.
 */
import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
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
import { useAssistantMessageId } from "@/components/rich/messageScope";
import { isServerId } from "@/lib/serverId";
import {
  lapsLeftAfterHold,
  playbackStart,
  playedThrough,
  remainingPlaybackDuration,
  rememberPlayedFigure,
} from "@/lib/animationPlayback";
import { useLowPower } from "@/lib/power/lowPower";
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
   * asks for one pass gets one pass. Nor while the phone saves power (Low Power
   * Mode, Battery Saver): one pass, then it rests on Play.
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
  { animated, autoplay, restAtEnd = false }: Options,
  reduceMotion: boolean | null,
  played: boolean,
): { start: number; autoplays: boolean } {
  const startsItself = animated && autoplay;
  // A figure played through before (a chat opened again, a row scrolled back into the
  // list) shows its last frame, with Play, instead of playing all over again.
  if (startsItself && reduceMotion === false && played) return { start: 1, autoplays: false };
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
  const lowPower = useLowPower();
  const repeat = loop && reduceMotion === false && !lowPower;
  // Played through is this reply's figure: a regenerated reply, or the same scene in a new
  // chat, plays. Only a saved reply's figure is remembered, under the id the server gave it:
  // one still streaming, a stopped reply kept as `streamed-…` or live talk's growing row has an
  // id about to change, and one outside a reply (a shared chat's page) none at all.
  const messageId = useAssistantMessageId();
  const memoryKey = isServerId(messageId) ? `${messageId}\u0000${resetKey}` : null;
  const memoryKeyRef = useRef(memoryKey);
  useEffect(() => {
    memoryKeyRef.current = memoryKey;
  }, [memoryKey]);
  // The laps a looping figure has left, kept across a hold off screen, and the run in progress.
  const lapsLeft = useRef(LOOP_LAPS);
  const running = useRef<{ at: number; rest: number } | null>(null);

  const markPlayed = useCallback(() => {
    if (memoryKeyRef.current !== null) rememberPlayedFigure(memoryKeyRef.current);
    setPlaying(null);
  }, []);
  /** Moves the clock on from where it is, from the top when it played through. */
  const run = useCallback(() => {
    cancelAnimation(progress);
    const start = playbackStart(progress.value);
    progress.value = start;
    const easing = Motion.easing.linear;
    const rest = remainingPlaybackDuration(duration, start);
    running.current = { at: Date.now(), rest };
    if (repeat && lapsLeft.current > 0) {
      // Finish this lap from where it was paused, then go round from the top.
      progress.value = withSequence(
        withTiming(1, { duration: rest, easing }),
        withRepeat(
          withSequence(withTiming(0, { duration: 0 }), withTiming(1, { duration, easing })),
          lapsLeft.current,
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

  const play = useCallback(() => {
    lapsLeft.current = LOOP_LAPS;
    setPlaying(figure);
  }, [figure]);
  const pause = useCallback(() => {
    cancelAnimation(progress);
    setPlaying(null);
  }, [progress]);

  useEffect(() => {
    cancelAnimation(progress);
    const played = memoryKeyRef.current !== null && playedThrough(memoryKeyRef.current);
    const { start, autoplays } = restingPlace({ duration, animated, autoplay, loop, resetKey, restAtEnd }, reduceMotion, played);
    lapsLeft.current = LOOP_LAPS;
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
    return () => {
      cancelAnimation(progress);
      const held = running.current;
      running.current = null;
      if (held && repeat) lapsLeft.current = lapsLeftAfterHold(lapsLeft.current, Date.now() - held.at, held.rest, duration);
    };
  }, [moving, progress, run, repeat, duration]);

  return { progress, isPlaying, play, pause, reduceMotion, placeRef: place.ref };
}
