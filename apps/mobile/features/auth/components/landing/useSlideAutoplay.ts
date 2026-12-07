import { useEffect, useState } from "react";
import { AccessibilityInfo, AppState } from "react-native";

import { onAppStateChange } from "@/lib/foregroundRefresh";
import { useLatestRef } from "@/lib/latestRef";
import { reportFailure } from "@/lib/sentry";
import { useReduceMotionSetting } from "@/lib/theme/motion";

/** How long a slide stays before the next turns in: its scene has played by then. */
export const AUTOPLAY_MS = 4000;

type Options = {
  /** The slide on screen. */
  index: number;
  count: number;
  /** The landing is on screen and laid out. */
  enabled: boolean;
  /** A finger is on the slides: nothing turns under it. */
  held: boolean;
  onTurn: (next: number) => void;
};

/**
 * Turns the slides by themselves, one every `AUTOPLAY_MS`, from the last back to the first.
 * Each new slide (a swipe's, a dot's or its own) and each finger lifted starts the wait
 * again. Nothing turns under Reduce Motion or a screen reader, which moves through the
 * slides itself, nor while the app is in the background.
 */
export function useSlideAutoplay({ index, count, enabled, held, onTurn }: Options): void {
  const reduceMotion = useReduceMotionSetting();
  const screenReader = useScreenReader();
  const active = useAppActive();
  const turn = useLatestRef(onTurn);

  // A setting not yet known is no answer: the slides wait for it rather than move first.
  const plays = enabled && !held && active && reduceMotion === false && screenReader === false;

  useEffect(() => {
    if (!plays || count < 2) return;
    const timer = setTimeout(() => turn.current((index + 1) % count), AUTOPLAY_MS);
    return () => clearTimeout(timer);
  }, [plays, index, count, turn]);
}

/** The OS screen reader (VoiceOver, TalkBack), or `null` until it is known. */
function useScreenReader(): boolean | null {
  const [on, setOn] = useState<boolean | null>(null);
  useEffect(() => {
    let mounted = true;
    const update = (enabled: boolean) => {
      if (mounted) setOn(enabled);
    };
    // Unknown stays unknown: a screen reader may be on, so the slides do not move.
    void AccessibilityInfo.isScreenReaderEnabled().then(update, (error: unknown) => {
      reportFailure("screen_reader_setting", error);
    });
    const sub = AccessibilityInfo.addEventListener("screenReaderChanged", update);
    return () => {
      mounted = false;
      sub.remove();
    };
  }, []);
  return on;
}

/** The app is in the foreground. */
function useAppActive(): boolean {
  const [active, setActive] = useState(AppState.currentState !== "background");
  useEffect(() => onAppStateChange((state) => setActive(state === "active")), []);
  return active;
}
