/** An axis-aligned box in canvas pixels: left, top, width and height. */
export type Box = { x: number; y: number; width: number; height: number };

/** Whether two boxes overlap, or come within `gap` px of each other. */
export function boxesOverlap(a: Box, b: Box, gap = 0): boolean {
  return (
    a.x < b.x + b.width + gap &&
    b.x < a.x + a.width + gap &&
    a.y < b.y + b.height + gap &&
    b.y < a.y + a.height + gap
  );
}

/** A line segment in canvas pixels. */
export type Segment = { x1: number; y1: number; x2: number; y2: number };

/**
 * The part of a segment inside a box (Liang–Barsky), or null when it misses. A ray traced
 * to a point far off the canvas gets its direction mark in the middle of what is actually
 * visible; a label keeps clear of every line that passes through its box.
 */
export function clipSegment(segment: Segment, rect: Box): Segment | null {
  const dx = segment.x2 - segment.x1;
  const dy = segment.y2 - segment.y1;
  let t0 = 0;
  let t1 = 1;
  const edges: [number, number][] = [
    [-dx, segment.x1 - rect.x],
    [dx, rect.x + rect.width - segment.x1],
    [-dy, segment.y1 - rect.y],
    [dy, rect.y + rect.height - segment.y1],
  ];
  for (const [p, q] of edges) {
    if (p === 0) {
      if (q < 0) return null;
      continue;
    }
    const r = q / p;
    if (p < 0) t0 = Math.max(t0, r);
    else t1 = Math.min(t1, r);
    if (t0 > t1) return null;
  }
  return {
    x1: segment.x1 + dx * t0,
    y1: segment.y1 + dy * t0,
    x2: segment.x1 + dx * t1,
    y2: segment.y1 + dy * t1,
  };
}
