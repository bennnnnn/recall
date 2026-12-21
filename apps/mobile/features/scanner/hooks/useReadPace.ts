import { useCallback, useEffect, useMemo, useRef } from "react";
import { createSynchronizable } from "react-native-worklets";

import { FRESH_READ_PACE, firstReadInterval, nextReadPace } from "@/features/scanner/model/frameThrottle";
import { isLowPower } from "@/lib/power/lowPower";

/**
 * When the camera thread last read a frame (`lastReadAt`: it checks and sets this frame to
 * frame, as VisionCamera's own async runner keeps its busy flag), and how long it waits
 * between reads (`readInterval`, set here and read there):
 * slower once the reading holds still or finds no text, back to full pace when it changes
 * (`nextReadPace`, told each read by `notePace`), and at full pace whenever the scanner
 * starts again (opened, back from a shot or the background). While the phone saves power, never
 * faster than the slow pace (`LOW_POWER_READ_INTERVAL_MS`), read at each start and each read.
 */
export function useReadPace(readEpoch: number, active: boolean) {
  const lastReadAt = useMemo(() => createSynchronizable(0), []);
  const readInterval = useMemo(() => createSynchronizable(firstReadInterval(isLowPower())), []);
  const paceRef = useRef(FRESH_READ_PACE);
  useEffect(() => {
    paceRef.current = FRESH_READ_PACE;
    readInterval.setBlocking(firstReadInterval(isLowPower()));
  }, [readEpoch, active, readInterval]);
  const notePace = useCallback(
    (hasText: boolean, stable: boolean) => {
      const { pace, intervalMs } = nextReadPace(paceRef.current, { hasText, stable }, Date.now(), isLowPower());
      paceRef.current = pace;
      if (intervalMs !== readInterval.getDirty()) readInterval.setBlocking(intervalMs);
    },
    [readInterval],
  );
  return { lastReadAt, readInterval, notePace };
}
