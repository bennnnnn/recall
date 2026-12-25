import { useCallback, useContext, useEffect, useRef, useState, type RefObject } from "react";
import { useWindowDimensions, type HostInstance } from "react-native";

import { richBlockPlace, RichViewportContext } from "@/lib/richViewport";

/** Frames a newly mounted block measures itself over, for its first layout. */
const FIRST_MEASURES = 6;

type RichBlockPlace = {
  /** Put on the block's root view. */
  ref: RefObject<HostInstance | null>;
  /** Measured at least once: until then `near` and `onScreen` say nothing. */
  measured: boolean;
  /** Within half a window of the part of the list that is seen. */
  near: boolean;
  /** Seen: in the part of the list between its header and composer, its screen showing. */
  onScreen: boolean;
  /** Its chat is under another screen (unfocused, or something over it): nobody sees it. */
  covered: boolean;
  /** `near`, and its chat the screen showing, a system prompt over the app or not. */
  close: boolean;
};

const UNMEASURED = { measured: false, near: false, onScreen: false };

/**
 * Where a rich block is on the chat's screen, measured each time the list moves or lays
 * out (`RichViewportContext`). With no list around it, a block is on screen. `measuring` false:
 * a block that no longer cares where it is (a settled link card) stops measuring, keeping its
 * last place.
 */
export function useRichBlockPlace(measuring = true): RichBlockPlace {
  const viewport = useContext(RichViewportContext);
  const ref = useRef<HostInstance>(null);
  const { height: windowHeight } = useWindowDimensions();
  const [place, setPlace] = useState(UNMEASURED);

  const measure = useCallback(() => {
    ref.current?.measureInWindow((_x, y, _width, height) => {
      if (height <= 0) return; // not laid out yet: the first frames below try again
      const next = { measured: true, ...richBlockPlace(y, height, windowHeight, viewport?.seen() ?? null) };
      setPlace((was) => (was.near === next.near && was.onScreen === next.onScreen && was.measured ? was : next));
    });
  }, [viewport, windowHeight]);

  useEffect(() => {
    if (!viewport || !measuring) return;
    // A block that mounts while the list stands still measures itself over its first
    // frames, until it is laid out; the list's moves measure it after that.
    let frames = FIRST_MEASURES;
    let frame = 0;
    const settle = () => {
      measure();
      frames -= 1;
      if (frames > 0) frame = requestAnimationFrame(settle);
    };
    frame = requestAnimationFrame(settle);
    const unsubscribe = viewport.subscribe(measure);
    return () => {
      cancelAnimationFrame(frame);
      unsubscribe();
    };
  }, [viewport, measure, measuring]);

  if (!viewport) return { ref, measured: true, near: true, onScreen: true, covered: false, close: true };
  return { ref, ...place, onScreen: place.onScreen && viewport.active, covered: !viewport.active, close: place.near && viewport.shown };
}
