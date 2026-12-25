/**
 * The screen a rich block sits on, told to the block by the list that draws it (the chat
 * thread). `subscribe` fires when the list moved or laid out, so a block measures where it
 * is; `seen` is the part of the window the list shows, between its header and its composer
 * (null before the list has measured itself); `active` is whether anyone can see the list
 * (its screen focused, nothing over it). A block with no viewport around it (a shared chat,
 * a preview) is always on screen.
 */
import { createContext } from "react";

import { createListenerSet } from "@/lib/listenerSet";

/** A band of the window, in points from its top. */
export type WindowBand = { top: number; bottom: number };

export type RichViewport = {
  subscribe: (listener: () => void) => () => void;
  seen: () => WindowBand | null;
  active: boolean;
  /** Its screen is the one showing: `active`, but for a system prompt over the app too. */
  shown: boolean;
};

export const RichViewportContext = createContext<RichViewport | null>(null);

/** How long the list waits between measurements while it scrolls. */
export const RICH_VIEWPORT_TICK_MS = 100;

/** How far past the seen band's edges a block still counts as near, in window heights. */
const RICH_NEAR_MARGIN = 0.5;

/**
 * A block's place, in window points: on screen is in the band the list shows (the whole
 * window before it is known), near is within half a window of that band.
 */
export function richBlockPlace(
  top: number,
  height: number,
  windowHeight: number,
  seen: WindowBand | null,
): { near: boolean; onScreen: boolean } {
  const bottom = top + height;
  const band = seen ?? { top: 0, bottom: windowHeight };
  const margin = windowHeight * RICH_NEAR_MARGIN;
  return {
    near: bottom > band.top - margin && top < band.bottom + margin,
    onScreen: bottom > band.top && top < band.bottom,
  };
}

/**
 * The list's side: `moved` on every scroll or layout change, at most one measurement every
 * `RICH_VIEWPORT_TICK_MS` (the first at once, the last when it settles). What `measureFirst`
 * names runs first on each, so the list measures its own band before its blocks theirs.
 */
export function createRichViewportFeed() {
  const changes = createListenerSet();
  let timer: ReturnType<typeof setTimeout> | null = null;
  let dirty = false;
  let beforeEach: (() => void) | null = null;
  const tick = () => {
    timer = null;
    if (!dirty) return;
    dirty = false;
    beforeEach?.();
    changes.emit();
    timer = setTimeout(tick, RICH_VIEWPORT_TICK_MS);
  };
  return {
    subscribe: changes.subscribe,
    measureFirst(measure: (() => void) | null) {
      beforeEach = measure;
    },
    moved() {
      dirty = true;
      if (timer === null) tick();
    },
    stop() {
      if (timer !== null) clearTimeout(timer);
      timer = null;
      dirty = false;
    },
  };
}
