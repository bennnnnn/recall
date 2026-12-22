import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type {
  GestureResponderEvent,
  NativeScrollEvent,
  NativeSyntheticEvent,
  ScrollViewInstance,
} from "react-native";
import type { FlashListRef } from "@shopify/flash-list";

import type { Message } from "@/lib/api";
import { useOpenAtEnd } from "@/features/chat/hooks/useOpenAtEnd";
import { useReaderDrag } from "@/features/chat/hooks/useReaderDrag";
import { useReaderTap } from "@/features/chat/hooks/useReaderTap";
import {
  getScrollThresholds,
  resolveListAnchor,
  resolveSettledPlace,
  shouldScrollToEndWhenPinned,
} from "@/features/chat/model/scrollLogic";
import { clearScheduledTimeout, scheduleTimeout } from "@/lib/scheduleTimeout";
import type { KeyboardSteps } from "@/features/chat/hooks/useKeyboardInset";
import { useLatestRef } from "@/lib/latestRef";

/** What the message list wires to the scroll owner. */
export type ChatListScroll = {
  onContentSizeChange: (width: number, height: number) => void;
  onListLayout: (height: number) => void;
  /** FlashList measured and placed the rows: called before that frame is drawn. */
  onLayoutCommit: () => void;
  /** A momentum starts (a flick, or on Android an animated scroll): the pin waits for its end. */
  onReaderScrollBegin: () => void;
  /** A finger started moving the list (a momentum's start is `onReaderScrollBegin`). */
  onReaderDragBegin: () => void;
  /** The reader let go: with speed, the flick's momentum follows and the pin keeps waiting. */
  onReaderScrollEndDrag: (event: NativeSyntheticEvent<NativeScrollEvent>) => void;
  /** A finger landed in, and lifted from, the thread: a tap's growth is left where it was tapped. */
  onReaderTouchStart: (event: GestureResponderEvent) => void;
  onReaderTouchEnd: (event: GestureResponderEvent) => void;
  /** A chat just opened and is not at its end yet: the list is drawn hidden. */
  hidden: boolean;
};

type Options = {
  chatId: string | null;
  messagesLength: number;
  streamActive: boolean;
  windowHeight: number;
  /** The keyboard's steps while it moves (no React state); the thread follows them at the bottom. */
  keyboardSteps: KeyboardSteps;
  /** The thread's newest message: whether the reply that just ended still grows (`replySettling`). */
  lastMessage?: Message;
};

type ListPlace = { scrollY: number; viewportHeight: number; contentHeight: number };

/**
 * Where the list is: from its scroll event, else asked of it (none before its first layout).
 * Asked, FlashList gives its rows' height only, short of the header, padding and footer
 * (the keyboard's lift): the scroll content's last height (`contentHeight`) holds them.
 */
function readListPlace(
  list: FlashListRef<Message> | null,
  event?: NativeSyntheticEvent<NativeScrollEvent>,
  contentHeight = 0,
): ListPlace | null {
  if (event) {
    const { contentOffset, contentSize, layoutMeasurement } = event.nativeEvent;
    return { scrollY: contentOffset.y, viewportHeight: layoutMeasurement.height, contentHeight: contentSize.height };
  }
  if (!list) return null;
  try {
    const scrollY = list.getAbsoluteLastScrollOffset();
    const rows = list.getChildContainerDimensions().height;
    return { scrollY, viewportHeight: list.getWindowSize().height, contentHeight: Math.max(rows, contentHeight) };
  } catch {
    return null;
  }
}

/**
 * One writer pins the list to the bottom. While the reader is at the bottom
 * and not dragging, every time the rows grow (streamed text, a settling reply's
 * chrome, follow-up questions, an image) the list follows them in the frame
 * they grew, after FlashList measured them, except rows a reader's tap just grew
 * (a quiz's result), which run on below what was tapped (`useReaderTap`).
 * FlashList's own autoscroll is off: two writers fought, and it ran a tick late.
 * An empty chat (the home) is never pinned: there is no thread to keep in view,
 * and following the keyboard's spacer as it grew scrolled the greeting off the
 * top until the keyboard settled.
 */
export function useChatScroll({ chatId, messagesLength, streamActive, windowHeight, keyboardSteps, lastMessage }: Options) {
  const listRef = useRef<FlashListRef<Message>>(null);
  const atBottomRef = useRef(true);
  const newMessageCountRef = useRef(0);
  const showScrollBtnRef = useRef(false);
  const listBottomPadRef = useRef(0);
  const maxScrollOffsetRef = useRef(0);
  const scrollOffsetRef = useRef(0);
  const viewportHeightRef = useRef(0);
  const keyboardScrollTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const contentHeightRef = useRef(0);
  const pinnedOverflowRef = useRef(false);
  /** Heights the pin last followed: FlashList's rows, and the scroll content. */
  const followedRef = useRef({ rows: 0, content: 0 });
  /** A highlighted message is being shown: the list is the highlight's to scroll, not the pin's. */
  const heldRef = useRef(false);
  const [showScrollToBottom, setShowScrollToBottom] = useState(false);
  const [scrollAwayCount, setScrollAwayCount] = useState(0);

  const messagesLenRef = useLatestRef(messagesLength);
  const { handlers: tapHandlers, claims: tapClaims } = useReaderTap(streamActive, messagesLength, lastMessage);

  const updateAtBottom = useCallback((atBottom: boolean) => {
    atBottomRef.current = atBottom;
    const shouldShow = !atBottom && messagesLenRef.current > 0;
    if (shouldShow === showScrollBtnRef.current) return;
    showScrollBtnRef.current = shouldShow;
    setShowScrollToBottom(shouldShow);
    if (!shouldShow) setScrollAwayCount(0);
  }, [messagesLenRef]);

  const measureScrollMetrics = useCallback((event?: NativeSyntheticEvent<NativeScrollEvent>) => {
    const place = readListPlace(listRef.current, event, contentHeightRef.current);
    if (!place) return null;
    scrollOffsetRef.current = place.scrollY;
    if (place.viewportHeight > 0) viewportHeightRef.current = place.viewportHeight;
    if (place.viewportHeight <= 0 || place.contentHeight <= 0) return null;
    const maxOffset = Math.max(0, place.contentHeight - place.viewportHeight);
    maxScrollOffsetRef.current = maxOffset;
    return { distanceFromBottom: maxOffset - place.scrollY, maxOffset };
  }, []);

  const readScrollThresholds = useCallback(() => {
    return getScrollThresholds({
      viewportHeight: viewportHeightRef.current,
      windowHeight,
      listBottomPad: listBottomPadRef.current,
    });
  }, [windowHeight]);

  /** The end, in this frame: FlashList's own scrollToEnd waits a tick and may scroll by index first. */
  const scrollToEndNow = useCallback(() => {
    const list = listRef.current;
    const scroller = list?.getNativeScrollRef() as ScrollViewInstance | null | undefined; // FlashList types the class
    if (scroller) scroller.scrollToEnd({ animated: false });
    else list?.scrollToEnd({ animated: false });
  }, []);

  const { hidden, openingRef, settleOpening, endOpening } = useOpenAtEnd({
    chatId,
    messagesLength,
    streamActive,
    heldRef,
    scrollToEndNow,
  });

  /** See useScrollHoldForHighlight. */
  const holdForHighlight = useCallback(
    (held: boolean) => {
      heldRef.current = held;
      if (held && openingRef.current) endOpening();
    },
    [endOpening, openingRef],
  );

  // `dragStart`: where the reader's finger took the list, for a stop the reader made.
  const syncScrollPosition = useCallback(
    (event?: NativeSyntheticEvent<NativeScrollEvent>, dragStart?: number) => {
      if (messagesLenRef.current === 0) return updateAtBottom(true);
      const metrics = measureScrollMetrics(event);
      if (!metrics) return;
      if (metrics.maxOffset <= 0) return updateAtBottom(true);
      const { distanceFromBottom } = metrics;
      const { atBottom, pull } = resolveSettledPlace({ ...readScrollThresholds(), distanceFromBottom,
        atBottom: atBottomRef.current, offset: scrollOffsetRef.current, dragStart });
      updateAtBottom(atBottom);
      if (pull && !heldRef.current) scrollToEndNow();
    },
    [readScrollThresholds, measureScrollMetrics, updateAtBottom, messagesLenRef, scrollToEndNow],
  );

  const drag = useReaderDrag(syncScrollPosition, scrollOffsetRef);
  const readerMovingRef = drag.movingRef;

  const scrollToEndIfAtBottom = useCallback((animated: boolean) => {
    if (!atBottomRef.current) return;
    const metrics = measureScrollMetrics();
    if (metrics && !shouldScrollToEndWhenPinned(metrics.maxOffset)) return;
    listRef.current?.scrollToEnd({ animated });
  }, [measureScrollMetrics]);

  /** Follow rows or content that grew, while the reader is at the bottom and not dragging. */
  const followGrowth = useCallback(
    (source: "rows" | "content", height: number) => {
      const growth = height - followedRef.current[source];
      followedRef.current[source] = height;
      const still = messagesLenRef.current > 0 && !readerMovingRef.current && !openingRef.current && !heldRef.current;
      if (growth <= 0.5 || !atBottomRef.current || !still) return;
      // Rows a tap grew run on below it; the keyboard's spacer (content) is always followed.
      if (source === "rows" && tapClaims()) {
        followedRef.current.content += growth; // The same growth's content change is the tap's too.
        if (growth > readScrollThresholds().hideAtBottom) updateAtBottom(false);
        return;
      }
      const metrics = measureScrollMetrics();
      if (metrics && !shouldScrollToEndWhenPinned(metrics.maxOffset)) return;
      scrollToEndNow();
    },
    [measureScrollMetrics, readScrollThresholds, scrollToEndNow, updateAtBottom, tapClaims, openingRef, readerMovingRef, messagesLenRef],
  );

  useEffect(() => {
    if (messagesLength > 0 && newMessageCountRef.current > 0) {
      const pending = newMessageCountRef.current;
      newMessageCountRef.current = 0;
      if (atBottomRef.current) {
        scrollToEndIfAtBottom(true);
      } else {
        setScrollAwayCount((c) => c + pending);
        showScrollBtnRef.current = true;
        setShowScrollToBottom(true);
      }
    }
  }, [messagesLength, scrollToEndIfAtBottom]);

  useEffect(() => {
    requestAnimationFrame(() => syncScrollPosition());
  }, [messagesLength, syncScrollPosition]);

  useEffect(() => {
    maxScrollOffsetRef.current = 0;
    scrollOffsetRef.current = 0;
    viewportHeightRef.current = 0;
    contentHeightRef.current = 0;
    pinnedOverflowRef.current = false;
    followedRef.current = { rows: 0, content: 0 };
    showScrollBtnRef.current = false;
    setShowScrollToBottom(false);
    setScrollAwayCount(0);
    atBottomRef.current = true;
  }, [chatId]);

  useEffect(() => () => clearScheduledTimeout(keyboardScrollTimerRef), []);

  // No haptic: image generation and live talk call this after every picture and voice
  // turn. The scroll button plays its own on press (ChatScrollFab).
  const scrollToLatest = useCallback(() => {
    drag.forget();
    listRef.current?.scrollToEnd({ animated: true });
    updateAtBottom(true);
  }, [updateAtBottom, drag]);

  const handleScroll = useCallback(
    (event: NativeSyntheticEvent<NativeScrollEvent>) => {
      syncScrollPosition(event);
      if (openingRef.current) settleOpening(measureScrollMetrics(event));
    },
    [syncScrollPosition, settleOpening, measureScrollMetrics, openingRef],
  );

  const { begin: handleReaderScrollBegin, beginDrag: handleReaderDragBegin, endDrag: handleReaderScrollEndDrag, end: handleScrollEnd } = drag;

  const alignListToContent = useCallback(() => {
    if (messagesLenRef.current === 0) return;
    const decision = resolveListAnchor({
      contentHeight: contentHeightRef.current,
      viewportHeight: viewportHeightRef.current,
      scrollOffset: scrollOffsetRef.current,
      atBottom: atBottomRef.current,
      pinnedOverflow: pinnedOverflowRef.current,
      readerMoving: readerMovingRef.current,
    });
    pinnedOverflowRef.current = decision.pinnedOverflow;
    if (decision.action === "top") {
      scrollOffsetRef.current = 0;
      listRef.current?.scrollToOffset({ offset: 0, animated: false });
      updateAtBottom(true);
      return;
    }
    if (decision.action === "end" && !heldRef.current) {
      scrollOffsetRef.current = Math.max(0, contentHeightRef.current - viewportHeightRef.current);
      scrollToEndNow();
    }
  }, [updateAtBottom, scrollToEndNow, messagesLenRef, readerMovingRef]);

  const handleContentSizeChange = useCallback(
    (_width: number, height: number) => {
      contentHeightRef.current = height;
      alignListToContent();
      followGrowth("content", height);
    },
    [alignListToContent, followGrowth],
  );

  const handleListLayout = useCallback(
    (height: number) => {
      if (height > 0) viewportHeightRef.current = height;
      alignListToContent();
    },
    [alignListToContent],
  );

  // An interactive dismiss is the reader's own drag; an opening or held list is
  // placed by its own rules.
  const keyboardMayMoveList = useCallback(
    () => messagesLenRef.current > 0 && !readerMovingRef.current && !openingRef.current && !heldRef.current,
    [readerMovingRef, openingRef, messagesLenRef],
  );

  // Each step restarts the wait, so the thread catches up wherever the keyboard
  // slows between steps, mid-animation, and once more after it stops.
  useEffect(
    () =>
      keyboardSteps.subscribe((height) => {
        if (height <= 0 || !keyboardMayMoveList()) return;
        scheduleTimeout(keyboardScrollTimerRef, 50, () => {
          if (keyboardMayMoveList()) scrollToEndIfAtBottom(true);
        });
      }),
    [keyboardSteps, scrollToEndIfAtBottom, keyboardMayMoveList],
  );

  const handleLayoutCommit = useCallback(() => {
    const list = listRef.current;
    if (!list) return;
    if (openingRef.current) {
      settleOpening(measureScrollMetrics());
      return;
    }
    try {
      followGrowth("rows", list.getChildContainerDimensions().height);
    } catch {
      // FlashList has no layout yet.
    }
  }, [followGrowth, measureScrollMetrics, settleOpening, openingRef]);

  const listScroll: ChatListScroll = useMemo(
    () => ({
      onContentSizeChange: handleContentSizeChange,
      onListLayout: handleListLayout,
      onLayoutCommit: handleLayoutCommit,
      onReaderScrollBegin: handleReaderScrollBegin,
      onReaderDragBegin: handleReaderDragBegin,
      onReaderScrollEndDrag: handleReaderScrollEndDrag,
      ...tapHandlers,
      hidden,
    }),
    [
      tapHandlers,
      handleContentSizeChange,
      handleListLayout,
      handleLayoutCommit,
      handleReaderScrollBegin,
      handleReaderDragBegin,
      handleReaderScrollEndDrag,
      hidden,
    ],
  );

  return {
    listRef, atBottomRef,
    listBottomPadRef,
    newMessageCountRef,
    showScrollToBottom,
    scrollAwayCount,
    scrollToLatest,
    handleScroll,
    handleScrollEnd,
    listScroll,
    holdForHighlight,
  };
}

/**
 * While a message is highlighted the list is the highlight's to scroll: an
 * opened chat is not put at its end and the bottom pin stands down, so neither
 * pulls the list back under the hit. A reply streaming takes the list back.
 */
export function useScrollHoldForHighlight(hold: (held: boolean) => void, held: boolean): void {
  useLayoutEffect(() => hold(held), [hold, held]);
}
