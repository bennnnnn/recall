import { useEffect, useRef } from "react";
import {
  AccessibilityInfo,
  findNodeHandle,
  type HostInstance,
  type LayoutChangeEvent,
  type ScrollViewInstance,
} from "react-native";

/**
 * What a menu card does as it opens: a screen reader starts on its first row, and rows that
 * still scroll (a card taller than the screen) say so: the bar flashes once and the current
 * choice is scrolled into view (the Language menu's checked row was below the fold, QA walk
 * 2026-12-02).
 */
export function useMenuOpening({
  visible,
  ready,
  contentHeight,
  maxHeight,
  rowHeight,
}: {
  visible: boolean;
  /** Placed: the anchor is measured, or the wait for it is over. */
  ready: boolean;
  contentHeight: number | null;
  maxHeight: number;
  rowHeight: number;
}) {
  const firstRowRef = useRef<HostInstance>(null);
  const scrollRef = useRef<ScrollViewInstance>(null);
  // The current choice's place and height as laid out: a row grows with Dynamic Type.
  const selected = useRef<{ y: number; height: number } | null>(null);
  const scrolls = contentHeight != null && contentHeight > maxHeight + 1;

  useEffect(() => {
    if (!visible || !ready) return;
    const frame = requestAnimationFrame(() => {
      const tag = findNodeHandle(firstRowRef.current);
      if (tag != null) AccessibilityInfo.setAccessibilityFocus(tag);
    });
    return () => cancelAnimationFrame(frame);
  }, [visible, ready]);

  useEffect(() => {
    if (!visible || !ready || !scrolls) return;
    const frame = requestAnimationFrame(() => {
      const row = selected.current;
      if (row && row.y + Math.max(row.height, rowHeight) > maxHeight) {
        scrollRef.current?.scrollTo({ y: Math.max(0, row.y - maxHeight / 2), animated: false });
      }
      scrollRef.current?.flashScrollIndicators?.();
    });
    return () => cancelAnimationFrame(frame);
  }, [visible, ready, scrolls, maxHeight, rowHeight]);

  const onSelectedLayout = (event: LayoutChangeEvent) => {
    const { y, height } = event.nativeEvent.layout;
    selected.current = { y, height };
  };

  return { firstRowRef, scrollRef, scrolls, onSelectedLayout };
}
