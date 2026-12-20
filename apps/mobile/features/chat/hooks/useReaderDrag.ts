import { useCallback, useEffect, useRef, type MutableRefObject } from "react";
import type { NativeScrollEvent, NativeSyntheticEvent } from "react-native";

import { clearScheduledTimeout, scheduleTimeout, type TimeoutHandle } from "@/lib/scheduleTimeout";

/** Let go faster than this (points per ms), a drag is a flick: momentum follows. */
const FLICK_VELOCITY = 0.01;
/** A flick's momentum starts within a frame or two; past this none is coming. */
export const MOMENTUM_WAIT_MS = 120;

type ScrollEvent = NativeSyntheticEvent<NativeScrollEvent>;

/**
 * Whether the reader is moving the list: from the drag's start to the end of
 * its scroll. A drag that ends with speed is a flick whose momentum begins a
 * moment later; the reader is still moving the list in between, so it stays
 * moving until the momentum ends, or until none came. `settle` reads where
 * the list is (from the event, when there is one), and whether the reader left it there.
 */
export function useReaderDrag(settle: (event?: ScrollEvent, byReader?: boolean) => void): {
  movingRef: MutableRefObject<boolean>;
  begin: () => void;
  beginDrag: () => void;
  endDrag: (event: ScrollEvent) => void;
  end: () => void;
} {
  const movingRef = useRef(false);
  /** A finger moved the list since the last stop: only then did the reader leave it there. */
  const draggedRef = useRef(false);
  const momentumWaitRef = useRef<TimeoutHandle>(null);

  /** A momentum's start: the reader's flick, or (on Android) the app's own animated scroll. */
  const begin = useCallback(() => {
    movingRef.current = true;
    clearScheduledTimeout(momentumWaitRef);
  }, []);

  const beginDrag = useCallback(() => {
    draggedRef.current = true;
    begin();
  }, [begin]);

  // `byReader`: the list stopped where the reader's finger left it. Not where an animated
  // scroll of the app's (the arrow, a send, the keyboard) took it: on Android that sends a
  // momentum's begin and end too (review of 2026-12-20).
  const end = useCallback(() => {
    clearScheduledTimeout(momentumWaitRef);
    const byReader = draggedRef.current;
    movingRef.current = false;
    draggedRef.current = false;
    settle(undefined, byReader);
  }, [settle]);

  const endDrag = useCallback(
    (event: ScrollEvent) => {
      if (Math.abs(event.nativeEvent.velocity?.y ?? 0) <= FLICK_VELOCITY) {
        end();
        return;
      }
      settle(event, true);
      scheduleTimeout(momentumWaitRef, MOMENTUM_WAIT_MS, end);
    },
    [end, settle],
  );

  useEffect(() => () => clearScheduledTimeout(momentumWaitRef), []);

  return { movingRef, begin, beginDrag, endDrag, end };
}
