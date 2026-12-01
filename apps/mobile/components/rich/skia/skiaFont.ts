/**
 * A bundled face for a Skia canvas, read once a session and shared by every figure that
 * draws in it. The figures' only way to load one: Skia's `useFont` is banned by lint.
 *
 * Skia's `useFont` reads the file again for each canvas, once, when it mounts. A read that
 * fails (in Expo Go the face comes over HTTP from Metro) gives no face and no error, and
 * that canvas kept it for its life: a circuit drew its wires and none of its labels, while
 * the same diagram in the next reply drew them. Here a face is read once; a read that
 * gives nothing is tried again, and every canvas waiting on it draws its labels when it
 * lands. A face already read draws with a figure's first frame.
 */
import { useCallback, useMemo, useSyncExternalStore } from "react";
import {
  loadData,
  Skia,
  type DataModule,
  type SkData,
  type SkFont,
  type SkTypeface,
} from "@shopify/react-native-skia";

import { createValueStore } from "@/lib/listenerSet";
import { reportFailure } from "@/lib/sentry";

/** How long after each failed read the next one starts, while a figure still waits for it. */
export const FACE_RETRY_DELAYS_MS = [500, 2000, 8000] as const;

type Face = {
  typeface: ReturnType<typeof createValueStore<SkTypeface | null>>;
  /** Figures on screen that draw in it. */
  waiting: number;
  reading: boolean;
  failures: number;
  retry: ReturnType<typeof setTimeout> | null;
};

const faces = new Map<DataModule, Face>();

function faceOf(source: DataModule): Face {
  let face = faces.get(source);
  if (!face) {
    face = { typeface: createValueStore<SkTypeface | null>(null), waiting: 0, reading: false, failures: 0, retry: null };
    faces.set(source, face);
  }
  return face;
}

const makeTypeface = (data: SkData) => Skia.Typeface.MakeFreeTypeFaceFromData(data);

/** The face, or null when the read failed or gave no face (an empty file: no error). */
async function readTypeface(source: DataModule): Promise<SkTypeface | null> {
  try {
    const typeface = await loadData(source, makeTypeface);
    if (!typeface) reportFailure("figure_font", new Error("The face's file read as no face"));
    return typeface;
  } catch (error) {
    reportFailure("figure_font", error);
    return null;
  }
}

/** Reads the face unless it is in or on its way; a read that gave nothing is tried again. */
function read(source: DataModule, face: Face): void {
  if (face.typeface.get() || face.reading) return;
  if (face.retry) clearTimeout(face.retry);
  face.retry = null;
  face.reading = true;
  void readTypeface(source).then((typeface) => {
    face.reading = false;
    if (typeface) {
      face.failures = 0;
      face.typeface.set(typeface);
      return;
    }
    const delay = FACE_RETRY_DELAYS_MS[face.failures];
    face.failures += 1;
    // Past the last delay the next figure to mount tries again.
    if (delay === undefined || face.waiting === 0) return;
    face.retry = setTimeout(() => {
      face.retry = null;
      if (face.waiting > 0) read(source, face);
    }, delay);
  });
}

/** A figure drawing in the face: it hears when the face lands, and its mount reads it. */
function watch(source: DataModule, listener: () => void): () => void {
  const face = faceOf(source);
  face.waiting += 1;
  const unsubscribe = face.typeface.subscribe(listener);
  // A figure mounting reads the face, or tries again at once a read that failed.
  read(source, face);
  return () => {
    face.waiting -= 1;
    unsubscribe();
  };
}

/**
 * The face in `source` at `size`, or null until it is read (and for a null `source`).
 * A drop-in for Skia's `useFont`.
 */
export function useSkiaFont(source: DataModule | null, size: number): SkFont | null {
  const subscribe = useCallback(
    (listener: () => void) => (source == null ? () => {} : watch(source, listener)),
    [source],
  );
  const typeface = useSyncExternalStore(subscribe, () => (source == null ? null : faceOf(source).typeface.get()));
  return useMemo(() => (typeface ? Skia.Font(typeface, size) : null), [size, typeface]);
}

/** Forgets every face read and stops their retries (tests). */
export function resetSkiaFontsForTest(): void {
  for (const face of faces.values()) {
    if (face.retry) clearTimeout(face.retry);
  }
  faces.clear();
}
