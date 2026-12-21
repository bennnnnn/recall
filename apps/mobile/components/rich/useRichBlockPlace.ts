import { useCallback, useContext, useEffect, useRef, useState, type RefObject } from "react";
import { useWindowDimensions, type HostInstance } from "react-native";

import { richBlockPlace, RichViewportContext } from "@/lib/richViewport";

/** Frames a newly mounted block measures itself over, for its first layout. */
const FIRST_MEASURES = 6;

type RichBlockPlace = {
  /** Put on the block's root view. */
  ref: RefObject<HostInstance | null>;
  /** Within half a screen of the visible part of the list. */
  near: boolean;
  /** Seen: on the visible part of the list, and its screen showing. */
  onScreen: boolean;
};

/**
 * Where a rich block is on the chat's screen, measured each time the list moves or lays
 * out (`RichViewportContext`). With no list around it, a block is on screen.
 */
export function useRichBlockPlace(): RichBlockPlace {
  const viewport = useContext(RichViewportContext);
  const ref = useRef<HostInstance>(null);
  const { height: windowHeight } = useWindowDimensions();
  const [place, setPlace] = useState({ near: true, onScreen: viewport === null });

  const measure = useCallback(() => {
    ref.current?.measureInWindow((_x, y, _width, height) => {
      if (height <= 0) return; // not laid out yet: the first frames below try again
      const next = richBlockPlace(y, height, windowHeight);
      setPlace((was) => (was.near === next.near && was.onScreen === next.onScreen ? was : next));
    });
  }, [windowHeight]);

  useEffect(() => {
    if (!viewport) return;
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
  }, [viewport, measure]);

  if (!viewport) return { ref, near: true, onScreen: true };
  return { ref, near: place.near, onScreen: place.onScreen && viewport.active };
}
