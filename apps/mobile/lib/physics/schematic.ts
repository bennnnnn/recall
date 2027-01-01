/** Bounded drawing data, never path commands or model-provided code. */
import { isJsonRecord } from "@/lib/fence/json";

const inks = ["ink", "muted", "primary", "secondary"] as const;
type Ink = (typeof inks)[number];
type Point = [number, number];
type Sample = [number, number, number];
export type Track = { ink: Ink; samples: Sample[]; ring: boolean };
export type Schematic = {
  strokes: { ink: Ink; points: Point[]; width: number }[];
  captions: { ink: Ink; x: number; y: number; text: string }[];
  tracks: Track[];
};

function within(v: unknown, max: number, min = 0): v is number {
  return typeof v === "number" && v >= min && v <= max;
}

function ink(v: unknown): v is Ink {
  return inks.includes(v as Ink);
}

function list(v: unknown, max: number, min = 1): v is unknown[] {
  return Array.isArray(v) && v.length >= min && v.length <= max;
}

function point(v: unknown): v is Point {
  return list(v, 2, 2) && within(v[0], 320) && within(v[1], 200);
}

function sample(v: unknown): v is Sample {
  return list(v, 3, 3) && within(v[0], 320) && within(v[1], 200) && within(v[2], 160);
}

export function parseSchematic(value: unknown): Schematic | null {
  if (!isJsonRecord(value) || !list(value.strokes, 64) || !list(value.captions, 16) ||
      !list(value.tracks, 16, 0)) return null;
  const result: Schematic = { strokes: [], captions: [], tracks: [] };
  for (const row of value.strokes) {
    if (!isJsonRecord(row) || !ink(row.ink) || !within(row.width, 12, 0.5) ||
        !list(row.points, 120, 2) || !row.points.every(point)) return null;
    result.strokes.push({ points: row.points, ink: row.ink, width: row.width });
  }
  for (const row of value.captions) {
    if (!isJsonRecord(row) || !ink(row.ink) || !within(row.x, 320) || !within(row.y, 200) ||
        typeof row.text !== "string" || !within([...row.text].length, 44, 1)) return null;
    result.captions.push({ x: row.x, y: row.y, ink: row.ink, text: row.text });
  }
  for (const row of value.tracks) {
    if (!isJsonRecord(row) || !ink(row.ink) || typeof row.ring !== "boolean" ||
        !list(row.samples, 120, 2) || !row.samples.every(sample)) return null;
    if (result.tracks.length && result.tracks[0].samples.length !== row.samples.length) return null;
    result.tracks.push({ samples: row.samples, ink: row.ink, ring: row.ring });
  }
  return result;
}

/** One shared frame, even for discontinuous loops such as fluid entering a pipe. */
export function sampleAt(samples: Sample[], progress: number): Sample {
  "worklet";
  const i = Math.floor(Math.max(0, Math.min(1, progress)) * samples.length);
  return samples[Math.min(i, samples.length - 1)];
}
