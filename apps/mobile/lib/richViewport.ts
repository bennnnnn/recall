/**
 * The screen a rich block sits on, told to the block by the list that draws it (the chat
 * thread). `subscribe` fires when the list moved or laid out, so a block measures where it
 * is; `active` is whether anyone can see the list (its screen focused, nothing over it).
 * A block with no viewport around it (a shared chat, a preview) is always on screen.
 */
import { createContext } from "react";

import { createListenerSet } from "@/lib/listenerSet";

export type RichViewport = {
  subscribe: (listener: () => void) => () => void;
  active: boolean;
};

export const RichViewportContext = createContext<RichViewport | null>(null);

/** How long the list waits between measurements while it scrolls. */
export const RICH_VIEWPORT_TICK_MS = 100;

/** How far past the screen's edges a block still counts as near, in screen heights. */
const RICH_NEAR_MARGIN = 0.5;

/** A place in the window, in points: near is within half a screen of it, on screen is seen. */
export function richBlockPlace(top: number, height: number, windowHeight: number): { near: boolean; onScreen: boolean } {
  const bottom = top + height;
  const margin = windowHeight * RICH_NEAR_MARGIN;
  return {
    near: bottom > -margin && top < windowHeight + margin,
    onScreen: bottom > 0 && top < windowHeight,
  };
}

/**
 * The list's side: `moved` on every scroll event, at most one measurement every
 * `RICH_VIEWPORT_TICK_MS` (the first at once, the last when the scroll stops).
 */
export function createRichViewportFeed() {
  const changes = createListenerSet();
  let timer: ReturnType<typeof setTimeout> | null = null;
  let dirty = false;
  const tick = () => {
    timer = null;
    if (!dirty) return;
    dirty = false;
    changes.emit();
    timer = setTimeout(tick, RICH_VIEWPORT_TICK_MS);
  };
  return {
    subscribe: changes.subscribe,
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
