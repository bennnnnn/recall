import { useCallback, useEffect, useMemo, useRef, type MutableRefObject } from "react";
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
 * the list is (from the event, when there is one), and where the reader's finger took it.
 */
export function useReaderDrag(
  settle: (event?: ScrollEvent, dragStart?: number) => void,
  offsetRef: MutableRefObject<number>,
): {
  movingRef: MutableRefObject<boolean>;
  begin: () => void;
  beginDrag: () => void;
  endDrag: (event: ScrollEvent) => void;
  end: () => void;
  forget: () => void;
} {
  const movingRef = useRef(false);
  /** Where a finger took hold of the list, until it stops: only a finger leaves it somewhere. */
  const dragStartRef = useRef<number | null>(null);
  const momentumWaitRef = useRef<TimeoutHandle>(null);

  /** A momentum's start: the reader's flick, or (on Android) the app's own animated scroll. */
  const begin = useCallback(() => {
    movingRef.current = true;
    clearScheduledTimeout(momentumWaitRef);
  }, []);

  const beginDrag = useCallback(() => {
    dragStartRef.current ??= offsetRef.current; // a grab mid-flick keeps the flick's start
    begin();
  }, [begin, offsetRef]);

  /** The app took the list (the arrow): where it stops is not the reader's. */
  const forget = useCallback(() => {
    dragStartRef.current = null;
  }, []);

  // `dragStart`: where the reader's finger took the list, when one did. Not an animated
  // scroll of the app's (the arrow, a send, the keyboard): on Android that sends a
  // momentum's begin and end too (review of 2026-12-20).
  const end = useCallback(() => {
    clearScheduledTimeout(momentumWaitRef);
    const start = dragStartRef.current ?? undefined;
    movingRef.current = false;
    dragStartRef.current = null;
    settle(undefined, start);
  }, [settle]);

  const endDrag = useCallback(
    (event: ScrollEvent) => {
      if (Math.abs(event.nativeEvent.velocity?.y ?? 0) <= FLICK_VELOCITY) {
        end();
        return;
      }
      settle(event, dragStartRef.current ?? undefined);
      scheduleTimeout(momentumWaitRef, MOMENTUM_WAIT_MS, end);
    },
    [end, settle],
  );

  useEffect(() => () => clearScheduledTimeout(momentumWaitRef), []);

  return useMemo(() => ({ movingRef, begin, beginDrag, endDrag, end, forget }), [begin, beginDrag, endDrag, end, forget]);
}
