import { useEffect, useMemo, useRef, useState } from "react";

import { preloadFigures } from "@/components/rich/LazyHeavyRich";
import type { Message } from "@/lib/api";
import { warmSvgMath } from "@/lib/math/svgMath";
import { scheduleIdleTask } from "@/lib/scheduleIdle";
import { getStreamingDraft, subscribeStreamingDraft } from "@/features/chat/model/streamingDraftStore";

/** The chat's own first frames and its cold-start work come before a warm-up. */
export const WARM_RENDERER_AFTER_MS = 2_000;
/** The latest messages are the ones read: older pages do not ask for a renderer. */
const RECENT_MESSAGES = 40;
/** A marker split across two draft flushes is still found. */
const MARKER_OVERLAP = 16;

/** A heavy renderer, and what says the open thread will draw with it. */
type RendererWarmUp = {
  /** Text in a recent message, or in the reply streaming in, that the renderer draws. */
  markers: RegExp;
  /** A step the turn reported (the draft's `phases`) after which its reply may draw with it. */
  phases?: ReadonlySet<string>;
  warm: () => void;
};

/**
 * What only the display-maths renderer (MathJax) draws: display maths, an
 * environment, a maths or answer fence, and the heavy operators an answer
 * card sends to it.
 */
export const DISPLAY_MATHS_MARKERS =
  /\$\$|\\\[|\\begin\{|```(?:math|answer)|\\(?:int|sum|lim|binom)(?![a-zA-Z])/;

/** The figures under a STEM answer (`preloadFigures`): a scene, a diagram or a graph. */
export const FIGURE_MARKERS = /```(?:simulation|graph)\b/;

/**
 * The server usually writes a figure's fence into the saved reply only (a physics direct reply
 * streams its own, which the markers find): a turn it read as maths or physics, the subject's
 * status (`status_phase` in `modules/math/subject.py` and `modules/physics/subject.py`), is the
 * signal that one may come.
 */
export const FIGURE_PHASES: ReadonlySet<string> = new Set(["calculating", "physics"]);

const DISPLAY_MATHS: RendererWarmUp = { markers: DISPLAY_MATHS_MARKERS, warm: warmSvgMath };
const FIGURES: RendererWarmUp = { markers: FIGURE_MARKERS, phases: FIGURE_PHASES, warm: preloadFigures };

function threadHas(messages: readonly Message[], markers: RegExp): boolean {
  for (let i = messages.length - 1, seen = 0; i >= 0 && seen < RECENT_MESSAGES; i -= 1, seen += 1) {
    if (markers.test(messages[i]!.content)) return true;
  }
  return false;
}

/**
 * Load one heavy renderer while the chat is idle, once the open thread or the reply
 * streaming into it says it will draw with it, so its first block draws at once instead
 * of waiting for the renderer to load. A chat that never needs it never loads it: the
 * load is a long task.
 */
function useWarmRenderer(messages: readonly Message[], warmUp: RendererWarmUp): void {
  const { markers, phases, warm } = warmUp;
  const mountedAt = useRef<number | null>(null);
  const threadNeeds = useMemo(() => threadHas(messages, markers), [messages, markers]);
  const [draftNeeds, setDraftNeeds] = useState(false);
  const wanted = threadNeeds || draftNeeds;

  useEffect(() => {
    mountedAt.current = Date.now();
  }, []);

  // The draft only grows while a reply streams: read each flush's new text and its step.
  useEffect(() => {
    if (wanted) return;
    let read = 0;
    return subscribeStreamingDraft(() => {
      const draft = getStreamingDraft();
      const text = draft?.content ?? "";
      if (text.length < read) read = 0;
      const fresh = text.slice(Math.max(0, read - MARKER_OVERLAP));
      read = text.length;
      const atPhase = draft?.phases?.some((phase) => phases?.has(phase)) === true;
      if (atPhase || markers.test(fresh)) setDraftNeeds(true);
    });
  }, [wanted, markers, phases]);

  useEffect(() => {
    if (!wanted) return;
    let cancelIdle: (() => void) | null = null;
    const now = Date.now();
    const wait = Math.max(0, (mountedAt.current ?? now) + WARM_RENDERER_AFTER_MS - now);
    const timer = setTimeout(() => {
      cancelIdle = scheduleIdleTask(warm);
    }, wait);
    return () => {
      clearTimeout(timer);
      cancelIdle?.();
    };
  }, [wanted, warm]);
}

/** The open chat's heavy renderers: display maths (MathJax) and the STEM figures (Skia). */
export function useWarmRenderers(messages: readonly Message[]): void {
  useWarmRenderer(messages, DISPLAY_MATHS);
  useWarmRenderer(messages, FIGURES);
}
