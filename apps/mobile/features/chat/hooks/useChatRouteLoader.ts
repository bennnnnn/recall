import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { FlashListRef } from "@shopify/flash-list";
import type { useRouter } from "expo-router";

import type { IconName } from "@/ui/icons/names";

import type { Message } from "@/lib/api";
import {
  chatHasThreadContent,
  markChatHasAssistant,
  shouldDiscardOnNewChat,
  shouldProbeEmptyChat,
} from "@/features/chat/model/draftLogic";
import { shouldInsertDrawerRowOnLeave } from "@/features/chat/model/titleRefresh";
import type { useDraftChat } from "@/features/chat/hooks/useDraftChat";
import { useChatHighlightScroll } from "@/features/chat/hooks/useChatHighlightScroll";
import type { ChatMetadata } from "@/features/chat/hooks/useChatMetadata";
import { useChatPaging } from "@/features/chat/hooks/useChatPaging";
import { useChatPageCacheWriter, useChatPageSync } from "@/features/chat/hooks/useChatPageCacheWriter";
import { useChatPendingPhotoRead } from "@/features/chat/hooks/useChatPendingPhotoRead";
import { useChatPageReconnect } from "@/features/chat/hooks/useChatPageReconnect";
import { useForegroundRefetch, useSilentRefetchChat } from "@/features/chat/hooks/useChatRefetch";
import { useChatRouteOpen } from "@/features/chat/hooks/useChatRouteOpen";
import { useOpenedTurnFollow } from "@/features/chat/hooks/useOpenedTurnFollow";
import type { useChatTitle } from "@/features/chat/hooks/useChatTitle";
import { firstUserText } from "@/features/chat/model/firstReply";
import { useLatestRef } from "@/lib/latestRef";
import type { EditThread } from "@/features/chat/model/threadEdit";
import type { useChatViewVersion } from "@/features/chat/hooks/useChatViewVersion";
import type { ActionFeedbackTone } from "@/ui/feedback/ActionBanner";
import type { ReadStamp } from "@/lib/network/outage";

type Router = ReturnType<typeof useRouter>;
type DraftChat = ReturnType<typeof useDraftChat>;

type Options = {
  token: string | null;
  routeChatId: string | undefined;
  routeHighlightMessage: string | undefined;
  view: ReturnType<typeof useChatViewVersion>;
  router: Router;
  draft: DraftChat;
  chatId: string | null;
  setChatId: React.Dispatch<React.SetStateAction<string | null>>;
  /** Changes the thread on screen; useChat owns it. */
  editThread: EditThread;
  messages: Message[];
  streaming: boolean;
  /** A picture is being made: the turn is busy, as while a reply streams. */
  imageGenerating?: boolean;
  stopGeneration: () => void;
  /** `useChat`'s `followOpenedTurn`: a page read that ends on the user's message, sent moments ago. */
  followOpenedTurn?: (messageId: string) => void;
  /** `useChat`'s `pageEdgesRef`: which ends of the thread have more pages beyond them. */
  pageEdgesRef?: { current: { older: boolean; newer: boolean } };
  listRef: React.RefObject<FlashListRef<Message> | null>;
  /** The open chat's title and flags (useChatMetadata): an open sets them, leaving puts them back. */
  metadata: Pick<ChatMetadata, "setChatTitle" | "applyMetadata" | "resetMetadata">;
  title: Pick<ReturnType<typeof useChatTitle>, "awaitTitle" | "handleFirstReply">;
  showActionBanner: (message: string, icon?: IconName, tone?: ActionFeedbackTone) => void;
  t: (key: string) => string;
};

type LeaveOptions = Pick<Options, "routeChatId" | "chatId" | "stopGeneration"> & {
  draft: Pick<DraftChat, "discardEmptyChat" | "clearDraftChat">;
  messagesRef: React.RefObject<Message[]>;
  turnBusy: () => boolean;
  handleFirstReply: Options["title"]["handleFirstReply"];
};

/** Leaves the open chat: its row reaches the drawer, an empty one goes, the draft is dropped. */
function useLeaveOpenChat({ routeChatId, chatId, stopGeneration, draft, messagesRef, turnBusy, handleFirstReply }: LeaveOptions) {
  const { discardEmptyChat, clearDraftChat } = draft;
  return useCallback(
    (opts?: { force?: boolean }) => {
      // Stop only when the open chat is being deleted. New chat / Home launch
      // must leave the in-flight reply running so it can finish in the background.
      if (opts?.force && turnBusy()) stopGeneration();
      const leavingMessages = messagesRef.current;
      if (!opts?.force && shouldInsertDrawerRowOnLeave(leavingMessages)) {
        void handleFirstReply({ chatId, firstUserText: firstUserText(leavingMessages), titleOnStream: false });
      }
      if (
        shouldDiscardOnNewChat(routeChatId) &&
        shouldProbeEmptyChat(chatHasThreadContent(leavingMessages))
      ) {
        discardEmptyChat(chatId);
      }
      clearDraftChat();
    },
    [stopGeneration, turnBusy, handleFirstReply, routeChatId, discardEmptyChat, chatId, clearDraftChat, messagesRef],
  );
}

/** Keep `useChat`'s view of the thread's pageable ends current. */
function usePageEdgesRef(edgesRef: { current: { older: boolean; newer: boolean } } | undefined, older: boolean, newer: boolean) {
  useLayoutEffect(() => { if (edgesRef) edgesRef.current = { older, newer }; }, [edgesRef, older, newer]);
}

/** Paging can enqueue a replacement before React commits the new rows: each one bumps the
 * revision, so a refresh read against the old rows knows it is stale. */
function usePageEdits(editThread: EditThread) {
  const pageRevision = useRef(0);
  const editPage = useCallback<EditThread>((rows, source) => {
    ++pageRevision.current;
    editThread(rows, source);
  }, [editThread]);
  return { pageRevision, editPage };
}

export function useChatRouteLoader({
  token, routeChatId, routeHighlightMessage, view, router, draft, chatId, setChatId, editThread, messages, streaming,
  imageGenerating = false, stopGeneration, followOpenedTurn, pageEdgesRef, listRef, metadata, title, showActionBanner, t,
}: Options) {
  const messagesRef = useLatestRef(messages);
  const { ref: viewRef, advance } = view;
  const { applyMetadata, resetMetadata } = metadata;
  const { awaitTitle, handleFirstReply } = title;
  const [chatLoading, setChatLoading] = useState(false);
  const [hasMoreOlder, setHasMoreOlder] = useState(false);
  const { sync: pageSync, notePageRead: notePageSynced, notePageUnmerged, clearPageSync } = useChatPageSync();
  const activeChatRef = useLatestRef(chatId);
  const { pageRevision, editPage } = usePageEdits(editThread);
  const paging = useChatPaging({ token, chatId, chatLoading, messages, editThread: editPage, hasMoreOlder, setHasMoreOlder,
    viewRef, activeChatRef, showActionBanner, t });
  const { resetPaging, hasMoreNewer } = paging;
  usePageEdgesRef(pageEdgesRef, hasMoreOlder, hasMoreNewer);
  // A chat left mid-reply and opened again: the reply may still be coming (useOpenedTurnFollow).
  const noteOpenedRead = useOpenedTurnFollow({
    // A highlighted message's window is on its way while its message is named (review of #2838).
    chatId, messages, busy: chatLoading || streaming || imageGenerating || hasMoreNewer || Boolean(routeHighlightMessage),
    follow: followOpenedTurn,
  });
  const notePageRead = useCallback((readChatId: string, stamp: ReadStamp) => {
    notePageSynced(readChatId, stamp);
    noteOpenedRead(readChatId);
  }, [notePageSynced, noteOpenedRead]);

  // AppState closures must read the latest streaming/loading flags.
  const streamingRef = useLatestRef(streaming);
  const chatLoadingRef = useLatestRef(chatLoading);
  const imageGeneratingRef = useLatestRef(imageGenerating);
  const knownAssistantChatId = chatId ?? routeChatId ?? null;
  const messagesHadContent = chatHasThreadContent(messages);
  useEffect(() => {
    if (knownAssistantChatId && messagesHadContent) markChatHasAssistant(knownAssistantChatId);
  }, [knownAssistantChatId, messagesHadContent]);
  const turnBusy = useCallback(
    () => streamingRef.current || imageGeneratingRef.current,
    [imageGeneratingRef, streamingRef],
  );

  /** No chat on screen: what Home and New chat show. */
  const clearView = useCallback(() => {
    setChatId(null);
    resetMetadata();
    editThread([], "view_cleared");
    setHasMoreOlder(false);
  }, [setChatId, resetMetadata, editThread]);
  const leaveOpenChat = useLeaveOpenChat({ routeChatId, chatId, stopGeneration, draft, messagesRef, turnBusy, handleFirstReply });
  const startNewChat = useCallback(
    (opts?: { force?: boolean }) => {
      advance();
      resetPaging();
      leaveOpenChat(opts);
      clearView();
      setChatLoading(false);
      if (routeChatId != null) router.setParams({ chatId: undefined });
    },
    [advance, leaveOpenChat, resetPaging, clearView, routeChatId, router],
  );

  const silentRefetchChat = useSilentRefetchChat({ token, pageRevision, viewRef, activeChatRef, messagesRef, setChatId, editThread,
    setHasMoreOlder, applyMetadata, notePageRead, turnBusy, hasMoreNewer });
  useForegroundRefetch({ token, chatId, routeChatId, streamingRef, chatLoadingRef, imageGeneratingRef,
    refetch: silentRefetchChat });
  useChatRouteOpen({ token, routeChatId, viewRef, draft, messagesRef, setChatId, setChatLoading, setHasMoreOlder,
    editThread, applyMetadata, resetMetadata, clearView, notePageRead, notePageUnmerged, clearPageSync, resetPaging,
    awaitTitle, startNewChat, showActionBanner, t });
  useChatPageCacheWriter({
    chatId, routeChatId, messages, busy: streaming, hasMoreOlder, hasMoreNewer, sync: pageSync,
    resync: silentRefetchChat,
  });
  // The route already names another chat (a drawer tap): the one still shown is being left, and
  // its held read goes with it rather than reading a page nobody will see.
  const leaving = routeChatId != null && routeChatId !== chatId;
  useChatPageReconnect({
    chatId, busy: () => leaving || hasMoreNewer || chatLoadingRef.current || turnBusy(), refetch: silentRefetchChat,
  });
  useChatPendingPhotoRead({ chatId, messages, busy: chatLoading || streaming || imageGenerating, refetch: silentRefetchChat });

  const { highlightedMessageId } = useChatHighlightScroll({
    chatLoading, routeChatId, routeHighlightMessage, router, messages, hasMoreOlder, hasMoreNewer,
    token, chatId, openAround: paging.openAround, listRef,
  });

  return {
    chatLoading,
    // Send waits only while nothing of the routed chat is on screen.
    historyPending: chatLoading && (messages.length === 0 || chatId !== (routeChatId ?? null)),
    hasMoreOlder,
    loadingOlder: paging.loadingOlder,
    loadOlderMessages: paging.loadOlderMessages,
    setOlderSeen: paging.setOlderSeen, setSeenRows: paging.setSeenRows,
    newerPage: paging.newerPage,
    jumpToLatest: paging.jumpToLatest, preferLatest: paging.preferLatest,
    highlightedMessageId,
    startNewChat,
  };
}
