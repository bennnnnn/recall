import { useCallback, useState } from "react";

import { GLIDE_MS } from "@/features/tour/components/Finger";
import type { Step } from "@/features/tour/hooks/useScript";
import type { Point } from "@/lib/tourStage";

/** The scene's finger, and the two steps a tap takes: glide there, then press as it lands. */
export function useTourFinger() {
  const [at, setAt] = useState<Point | null>(null);
  const [taps, setTaps] = useState(0);
  const tap = useCallback(
    (after: number, point: Point, run: () => void): Step[] => [
      { after, run: () => setAt(point) },
      {
        after: GLIDE_MS + 80,
        run: () => {
          setTaps((count) => count + 1);
          run();
        },
      },
    ],
    [],
  );
  const lift = useCallback(() => setAt(null), []);
  return { finger: { at, taps }, tap, lift };
}
