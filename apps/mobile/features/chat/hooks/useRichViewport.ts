import { useContext, useEffect, useMemo, useState } from "react";
import type { NativeScrollEvent, NativeSyntheticEvent } from "react-native";

import { PictureScreenActive } from "@/features/images/model/pictureVisibility";
import { useAppActive } from "@/hooks/useAppActive";
import { createRichViewportFeed, type RichViewport } from "@/lib/richViewport";

type ScrollHandler = (event: NativeSyntheticEvent<NativeScrollEvent>) => void;

/**
 * The thread's `RichViewportContext`: the rich blocks in it measure where they are as it
 * scrolls, and nobody sees them while the screen is behind another, covered, or the app
 * is in the background. Hand the list `onScroll`, and call `moved` when its rows change.
 */
export function useRichViewport(onScroll: ScrollHandler, covered: boolean) {
  const [feed] = useState(createRichViewportFeed);
  useEffect(() => feed.stop, [feed]);
  const focused = useContext(PictureScreenActive);
  const appActive = useAppActive();
  const active = focused && appActive && !covered;
  const viewport = useMemo<RichViewport>(() => ({ subscribe: feed.subscribe, active }), [feed, active]);
  const scrolled = useMemo<ScrollHandler>(
    () => (event) => {
      feed.moved();
      onScroll(event);
    },
    [feed, onScroll],
  );
  return { viewport, onScroll: scrolled, moved: feed.moved };
}
