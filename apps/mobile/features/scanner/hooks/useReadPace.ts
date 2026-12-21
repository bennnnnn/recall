import { useCallback, useEffect, useMemo, useRef } from "react";
import { createSynchronizable } from "react-native-worklets";

import { FRESH_READ_PACE, LIVE_READ_INTERVAL_MS, nextReadPace } from "@/features/scanner/model/frameThrottle";

/**
 * When the camera thread last read a frame (`lastReadAt`: it checks and sets this frame to
 * frame, as VisionCamera's own async runner keeps its busy flag), and how long it waits
 * between reads (`readInterval`, set here and read there):
 * slower once the reading holds still or finds no text, back to full pace when it changes
 * (`nextReadPace`, told each read by `notePace`), and at full pace whenever the scanner
 * starts again (opened, back from a shot or the background).
 */
export function useReadPace(readEpoch: number, active: boolean) {
  const lastReadAt = useMemo(() => createSynchronizable(0), []);
  const readInterval = useMemo(() => createSynchronizable(LIVE_READ_INTERVAL_MS), []);
  const paceRef = useRef(FRESH_READ_PACE);
  useEffect(() => {
    paceRef.current = FRESH_READ_PACE;
    readInterval.setBlocking(LIVE_READ_INTERVAL_MS);
  }, [readEpoch, active, readInterval]);
  const notePace = useCallback(
    (hasText: boolean, stable: boolean) => {
      const { pace, intervalMs } = nextReadPace(paceRef.current, { hasText, stable }, Date.now());
      paceRef.current = pace;
      if (intervalMs !== readInterval.getDirty()) readInterval.setBlocking(intervalMs);
    },
    [readInterval],
  );
  return { lastReadAt, readInterval, notePace };
}
