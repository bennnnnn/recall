import { useCallback, useEffect, useMemo, useRef } from "react";
import type { GestureResponderEvent } from "react-native";

import {
  grewFromReaderTap,
  isTap,
  type ReaderTap,
  replySettling,
} from "@/features/chat/model/scrollLogic";
import type { Message } from "@/lib/api";
import { useLatestRef } from "@/lib/latestRef";

/**
 * The reader's taps in the thread, for the bottom pin (`useChatScroll`): rows a tap just
 * grew (a quiz's result) are the tap's, and run on below what was tapped. A tap while a reply
 * streams, or settles after (its follow-up questions or photo still owed, `replySettling`),
 * is not one.
 */
export function useReaderTap(streamActive: boolean, messagesLength: number, lastMessage?: Message) {
  const streamActiveRef = useLatestRef(streamActive);
  const messagesRef = useLatestRef(messagesLength);
  const lastRef = useLatestRef(lastMessage);
  const touchStartRef = useRef({ x: 0, y: 0 });
  const tapRef = useRef<ReaderTap | null>(null);
  /** When the last reply's stream ended: its settling growth is still the pin's to follow. */
  const streamEndedAtRef = useRef(0);
  const streamedRef = useRef(streamActive);

  useEffect(() => {
    if (streamedRef.current && !streamActive) streamEndedAtRef.current = Date.now();
    streamedRef.current = streamActive;
  }, [streamActive]);

  const onReaderTouchStart = useCallback((event: GestureResponderEvent) => {
    touchStartRef.current = { x: event.nativeEvent.pageX, y: event.nativeEvent.pageY };
  }, []);

  const onReaderTouchEnd = useCallback(
    (event: GestureResponderEvent) => {
      const end = { x: event.nativeEvent.pageX, y: event.nativeEvent.pageY };
      const settling = replySettling(lastRef.current, Date.now(), streamEndedAtRef.current);
      const tapped = isTap(touchStartRef.current, end) && !streamActiveRef.current && !settling;
      tapRef.current = tapped ? { at: Date.now(), messages: messagesRef.current } : null;
    },
    [messagesRef, streamActiveRef, lastRef],
  );

  /** Whether rows that grow now grew from the reader's last tap. */
  const claims = useCallback(
    () =>
      grewFromReaderTap({
        tap: tapRef.current,
        now: Date.now(),
        messages: messagesRef.current,
        streaming: streamActiveRef.current,
      }),
    [messagesRef, streamActiveRef],
  );

  const handlers = useMemo(
    () => ({ onReaderTouchStart, onReaderTouchEnd }),
    [onReaderTouchStart, onReaderTouchEnd],
  );
  return { handlers, claims };
}
