import { useCallback, useMemo, useRef } from "react";

type Crop = {
  resetRegion: () => void;
  /** Times the student moved or resized the frame (`useMathScannerCrop`). */
  adjustments: () => number;
};

/**
 * The live crop frame's reset, and whether the student has moved or resized it since. On the
 * General tab a shot keeps the whole page unless the frame was moved: then the frame decides.
 */
export function useLiveFrame({ resetRegion, adjustments }: Crop) {
  const base = useRef(0);
  const reset = useCallback(() => {
    resetRegion();
    base.current = adjustments();
  }, [adjustments, resetRegion]);
  const moved = useCallback(() => adjustments() !== base.current, [adjustments]);
  return useMemo(() => ({ reset, moved }), [moved, reset]);
}
