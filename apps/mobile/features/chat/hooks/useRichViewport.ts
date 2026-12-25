import { useContext, useEffect, useMemo, useRef, useState } from "react";
import type { HostInstance, NativeScrollEvent, NativeSyntheticEvent } from "react-native";

import { PictureScreenActive } from "@/features/images/model/pictureVisibility";
import { useAppActive } from "@/hooks/useAppActive";
import { createRichViewportFeed, type RichViewport, type WindowBand } from "@/lib/richViewport";

type ListHandlers = {
  onScroll: (event: NativeSyntheticEvent<NativeScrollEvent>) => void;
  onContentSizeChange?: (width: number, height: number) => void;
  onLayoutCommit?: () => void;
};

/**
 * The thread's `RichViewportContext`: the rich blocks in it measure where they are as it
 * scrolls or lays out (a card above expanding, a reply growing), and nobody sees them while
 * the screen is behind another, covered, or the app is in the background. Put `areaRef` on
 * the list's area and hand the list the returned handlers; call `moved` when its rows change.
 * `inset` is what of the area its header and composer cover.
 */
export function useRichViewport(handlers: ListHandlers, covered: boolean, inset: { top: number; bottom: number }) {
  const areaRef = useRef<HostInstance>(null);
  const insetRef = useRef(inset);
  const seenRef = useRef<WindowBand | null>(null);
  useEffect(() => {
    insetRef.current = inset;
  }, [inset]);
  const [feed] = useState(createRichViewportFeed);
  useEffect(() => {
    feed.measureFirst(() =>
      areaRef.current?.measureInWindow((_x, y, _width, height) => {
        if (height > 0) seenRef.current = { top: y + insetRef.current.top, bottom: y + height - insetRef.current.bottom };
      }),
    );
    return () => {
      feed.measureFirst(null);
      feed.stop();
    };
  }, [feed]);
  const focused = useContext(PictureScreenActive);
  const appActive = useAppActive();
  const shown = focused && !covered;
  const active = shown && appActive;
  const viewport = useMemo<RichViewport>(
    () => ({ subscribe: feed.subscribe, seen: () => seenRef.current, active, shown }),
    [feed, active, shown],
  );
  const { onScroll, onContentSizeChange, onLayoutCommit } = handlers;
  const list = useMemo(
    () => ({
      onScroll: (event: NativeSyntheticEvent<NativeScrollEvent>) => {
        feed.moved();
        onScroll(event);
      },
      onContentSizeChange: (width: number, height: number) => {
        feed.moved();
        onContentSizeChange?.(width, height);
      },
      onLayoutCommit: () => {
        feed.moved();
        onLayoutCommit?.();
      },
    }),
    [feed, onScroll, onContentSizeChange, onLayoutCommit],
  );
  return { viewport, list, moved: feed.moved, areaRef };
}
