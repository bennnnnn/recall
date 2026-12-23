import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FlashListRef } from "@shopify/flash-list";
import { useRouter } from "expo-router";

import type { Message } from "@/lib/api";
import { getSessionGeneration } from "@/lib/auth/session";
import { useLatestRef } from "@/lib/latestRef";
import { registerChatHighlightClearer } from "@/features/chat/drawer/drawer";

type Router = ReturnType<typeof useRouter>;
type ViewOwner = { session: number; chatId: string | null };
type HighlightRequest = { owner: ViewOwner; id: string; loading?: boolean; windowed?: boolean };
type Options = {
  initialWindowRef?: React.MutableRefObject<string | undefined>;
  routeChatId?: string;
  routeHighlightMessage: string | undefined;
  router: Router;
  messages: Message[];
  chatLoading?: boolean;
  token: string | null;
  chatId: string | null;
  /** Show the window of messages around one; false when it could not be read. */
  cancelWindow?: () => void;
  openAround: (messageId: string) => Promise<boolean>;
  listRef: React.RefObject<FlashListRef<Message> | null>;
};
const HIGHLIGHT_MS = 3500;

/**
 * Bring a highlighted message (a Library item's) into view and highlight it. One beyond
 * the loaded thread opens the window around it in one read; it was paged toward 40 messages
 * at a time (code-health audit NET-18).
 */
export function useChatHighlightScroll({
  initialWindowRef, routeChatId, routeHighlightMessage, router, messages, chatLoading = false,
  token, chatId, openAround, cancelWindow, listRef,
}: Options) {
  const session = getSessionGeneration();
  const destination = routeChatId ?? chatId;
  // A new owner for each chat and account: a request from another one does nothing.
  const owner = useMemo<ViewOwner>(() => ({ session, chatId: destination }), [session, destination]);
  const ownerRef = useLatestRef(owner);
  const latest = useLatestRef({ messages, chatId, token });
  const mounted = useRef(true);
  const pending = useRef<HighlightRequest | null>(null);
  const [highlight, setHighlight] = useState<HighlightRequest | null>(null);
  const frame = useRef<number | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const cancelScheduled = useCallback(() => {
    if (frame.current != null) cancelAnimationFrame(frame.current);
    if (timer.current != null) clearTimeout(timer.current);
    frame.current = null;
    timer.current = null;
  }, []);
  const current = useCallback(() => mounted.current && ownerRef.current === owner &&
    session === getSessionGeneration() && Boolean(latest.current.token), [owner, session, ownerRef, latest]);

  const clearHighlight = useCallback(() => {
    pending.current = null;
    cancelScheduled();
    setHighlight(null);
  }, [cancelScheduled]);
  useEffect(() => registerChatHighlightClearer(clearHighlight), [clearHighlight]);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; pending.current = null; cancelScheduled(); };
  }, [cancelScheduled]);
  useEffect(() => {
    clearHighlight();
  }, [owner, clearHighlight]);
  useEffect(() => {
    if (!routeHighlightMessage || !owner.chatId || !current()) return;
    cancelScheduled();
    cancelWindow?.();
    // A window already requested on route open (including a missing anchor)
    // must not be requested again when the fallback page arrives.
    const request = { owner, id: routeHighlightMessage, windowed: initialWindowRef?.current === routeHighlightMessage };
    if (initialWindowRef) initialWindowRef.current = undefined;
    pending.current = request;
    setHighlight(request);
    router.setParams({ highlightMessage: undefined });
  }, [initialWindowRef, routeHighlightMessage, owner, current, router, cancelScheduled, cancelWindow]);

  useEffect(() => {
    const request = pending.current;
    if (!request || request.owner !== owner || !current() || chatId !== owner.chatId) return;
    const index = messages.findIndex((message) => message.id === request.id);
    if (index >= 0) {
      if (frame.current != null) return;
      frame.current = requestAnimationFrame(() => {
        frame.current = null;
        if (!current() || pending.current !== request || latest.current.chatId !== owner.chatId) return;
        // Another page may have prepended rows since this frame was scheduled.
        const latestIndex = latest.current.messages.findIndex((message) => message.id === request.id);
        if (latestIndex < 0) return;
        listRef.current?.scrollToIndex({ index: latestIndex, animated: true, viewPosition: 0.5 });
        pending.current = null;
        timer.current = setTimeout(() => {
          timer.current = null;
          if (current()) setHighlight((value) => value === request ? null : value);
        }, HIGHLIGHT_MS);
      });
      return;
    }
    // Not in the loaded thread: read the window around it, once.
    if (request.loading || chatLoading) return;
    // Its window was read and the row is not shown, an empty thread included (a failed read with
    // no saved page): the request is over (review of #3163).
    if (request.windowed) {
      pending.current = null;
      setHighlight((value) => value === request ? null : value);
      return;
    }
    // Read even when nothing more is to be paged: the hit may be newer than the thread shown,
    // sent from another device to a chat this view loaded whole (review of #3163).
    if (messages.length === 0) return;
    request.loading = true;
    void openAround(request.id).then((shown) => {
      request.loading = false;
      request.windowed = true;
      if (shown || pending.current !== request) return;
      pending.current = null;
      if (current()) setHighlight((value) => (value === request ? null : value));
    });
    // `highlight`: a request on a view where nothing else changes (the same chat, loaded) still runs.
  }, [highlight, owner, current, chatId, messages, chatLoading, openAround, listRef, latest]);

  return { highlightedMessageId: highlight?.owner === owner && token ? highlight.id : null };
}
