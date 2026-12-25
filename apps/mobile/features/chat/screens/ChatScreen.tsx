import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  useWindowDimensions,
  View,
  type HostInstance,
} from "react-native";
import { registerNewChat, setActiveChatIdGlobal } from "@/features/chat/drawer/drawer";
import { useIsFocused, useLocalSearchParams, useNavigation, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useTranslation } from "react-i18next";

import { AndroidBackScreen } from "@/ui/overlay/useAndroidBack";
import { useTheme } from "@/lib/theme/colors";
import { useLatestRef } from "@/lib/latestRef";
import { routeServerId } from "@/lib/serverId";
import { ChatScreenBody } from "@/features/chat/components/ChatScreenBody";
import { ChatScreenMenuSheets } from "@/features/chat/components/ChatScreenMenuSheets";
import { chatMenuSheetProps } from "@/features/chat/components/chatMenuSheetProps";
import { liveTalkFromMenu } from "@/features/chat/model/liveTalkFromMenu";
import { LazyLiveTalkOverlay } from "@/features/speech/components/LazyLiveTalkOverlay";
import { makeChatScreenStyles } from "@/features/chat/components/chatScreenStyles";
import { COMPOSER_HEIGHT } from "@/features/chat/components/ChatComposer";
import { composerAttachmentExtra } from "@/features/attachments/components/ComposerAttachmentPreview";
import { DrawerShell } from "@/features/chat/drawer/DrawerShell";
import { ComposerDraftProvider, useComposerDraftActivity } from "@/features/chat/context/ComposerDraftContext";
import { ChatReplyProviders } from "@/features/chat/components/ChatReplyProviders";
import { useAuth } from "@/contexts/AuthContext";
import { useChat } from "@/features/chat/hooks/useChat";
import { useChatActions } from "@/features/chat/hooks/useChatActions";
import { useChatComposerState } from "@/features/chat/hooks/useChatComposerState";
import { useEnsureChatId } from "@/features/chat/hooks/useEnsureChatId";
import { useChatComposerWiring } from "@/features/chat/hooks/useChatComposerWiring";
import { useChatDraftWarmup } from "@/features/chat/hooks/useChatDraftWarmup";
import { useChatLayoutMetrics } from "@/features/chat/hooks/useChatLayoutMetrics";
import { useChatMessageList } from "@/features/chat/hooks/useChatMessageList";
import { useChatMetadata } from "@/features/chat/hooks/useChatMetadata";
import { useChatTitle } from "@/features/chat/hooks/useChatTitle";
import { useChatRegenerate } from "@/features/chat/hooks/useChatRegenerate";
import type { LatestOutcome } from "@/features/chat/hooks/useChatPaging";
import { useChatRouteLoader } from "@/features/chat/hooks/useChatRouteLoader";
import { useChatScroll, useScrollHoldForHighlight } from "@/features/chat/hooks/useChatScroll";
import { useChatSend } from "@/features/chat/hooks/useChatSend";
import { useChatViewVersion } from "@/features/chat/hooks/useChatViewVersion";
import { useDraftReturnSlot, useReturnedDraft } from "@/features/chat/hooks/useReturnedDraft";
import { useDraftChat } from "@/features/chat/hooks/useDraftChat";
import { useOfflineRetry, useSendWaiting } from "@/features/chat/hooks/useOfflineRetry";
import { useUpgradeSheet } from "@/features/chat/hooks/useUpgradeSheet";
import { useModels } from "@/hooks/useModels";
import { useNetwork } from "@/contexts/NetworkContext";
import { useChatErrorHandlers, useChatErrorRecovery, useChatStreamLifecycle } from "@/features/chat/hooks/useChatErrorHandlers";
import { useQuotaNudge } from "@/features/chat/hooks/useQuotaNudge";
import { useUploadFailureReport } from "@/features/chat/hooks/useUploadFailureReport";
import { useChatScreenBodyProps } from "@/features/chat/hooks/useChatScreenBodyProps";
import { useWelcomePlans } from "@/features/billing/hooks/useWelcomePlans";
import { isComposerMenuOverlayOpen, CHAT_COMPOSER_MIN_BOTTOM_PAD } from "@/features/chat/model/composerLogic";
import { locationSwitchOf } from "@/features/chat/model/resolveClientGeoForQuery";
import { PictureScreenActive } from "@/features/images/model/pictureVisibility";
import { IMAGE_GEN_PENDING_ASSISTANT_ID } from "@/features/images/model/imageGenMessages";
import { useChatImageGeneration } from "@/features/chat/hooks/useChatImageGeneration";
import { useSendUpload } from "@/features/chat/hooks/useSendUpload";
import { useScreenHeight } from "@/features/chat/hooks/useScreenHeight";
import { sendStatusLine } from "@/features/chat/model/sendUpload";
import { useKeyboardInset } from "@/features/chat/hooks/useKeyboardInset";
import { firstUserText } from "@/features/chat/model/firstReply";

/**
 * The route's chat and the message a Library item opens it at; anything but one server id names
 * none, so a crafted link (`raylem://?chatId=..%2Fchats`) opens a fresh chat (`routeServerId`).
 */
function useChatRouteState() {
  const params = useLocalSearchParams<{ chatId?: string; highlightMessage?: string }>();
  const routeChatId = routeServerId(params.chatId);
  const view = useChatViewVersion(routeChatId);
  return {
    routeChatId, view,
    routeHighlightMessage: routeServerId(params.highlightMessage),
  };
}

/**
 * Shows the newest message, for the scroll-to-latest button, the error card's jump, a send and a
 * live talk call: from an old message's window, the newest page first; otherwise the older window
 * lets go and the list scrolls. It reads the thread as it is when called (a call asks after its
 * checks), and is one function, so the chrome's memo holds through a stream (review of #3166).
 * False when the newest page could not be read.
 */
function useScrollToLatest(
  newerPage: unknown, jumpToLatest: () => Promise<LatestOutcome>, preferLatest: () => void, toEnd: () => void,
): () => Promise<boolean> {
  const newer = useLatestRef(newerPage);
  const jump = useLatestRef(jumpToLatest);
  return useCallback(async () => {
    const old = newer.current;
    const outcome = old ? await jump.current() : "shown";
    // Another chat is open now: its list stays where it is.
    if (outcome === "left") return false;
    if (!old) preferLatest();
    toEnd();
    return outcome === "shown";
  }, [newer, jump, preferLatest, toEnd]);
}

function ChatScreen() {
  const { token, user, updateUser, profileValidated } = useAuth();
  // The launch cache holds no Location switch: "unknown" until the server has said.
  const locationSwitch = locationSwitchOf(user?.location_enabled, profileValidated);
  const { t } = useTranslation();
  const C = useTheme();
  const s = useMemo(() => makeChatScreenStyles(C), [C]);
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const { fontScale } = useWindowDimensions(), windowHeight = useScreenHeight();
  const { routeChatId, routeHighlightMessage, view } = useChatRouteState();

  const [chatId, setChatId] = useState<string | null>(null);
  const metadata = useChatMetadata(chatId);
  const title = useChatTitle({ token, chatId, setChatTitle: metadata.setChatTitle });
  const composerActive = useComposerDraftActivity();
  const draft = useDraftChat({ chatId, intent: composerActive });
  const { isPaid, autoEnabled, modelEnabledSet, AUTO_MODEL_ID } = useModels();
  const errors = useChatErrorHandlers(isPaid, { token, chatId });
  const { chatError, dismissChatError } = errors;
  const quotaNudge = useQuotaNudge({ isPaid, chatError, dismissChatError });
  const draftReturn = useDraftReturnSlot(); // bound to the composer by useReturnedDraft, below
  const chat = useChat(token, draft.activeChatId, {
    onFirstReply: title.handleFirstReply,
    onError: errors.handleChatError,
    onUsage: quotaNudge.applyTurnUsage,
    onDraftReturned: draftReturn.forward,
  });
  const { messages, editThread, streaming, finalizing, stopGeneration } = chat;
  useChatDraftWarmup({ chatId: draft.activeChatId, composing: composerActive, connect: chat.connect });
  const llmBusy = streaming || finalizing;

  const idleComposerBottomPad = Math.max(insets.bottom, CHAT_COMPOSER_MIN_BOTTOM_PAD);
  const keyboard = useKeyboardInset({ idleBottomPad: idleComposerBottomPad });
  const scroll = useChatScroll({
    chatId, messagesLength: messages.length, streamActive: llmBusy, windowHeight, keyboardSteps: keyboard.keyboardSteps, lastMessage: messages.at(-1),
  });
  const chatActions = useChatActions({ token, chatId, messages, editThread, t, ...metadata });
  const { showActionBanner } = chatActions;
  const { selectedModel } = useChatComposerState({ autoEnabled, modelEnabledSet, autoModelId: AUTO_MODEL_ID });
  const { isOffline } = useNetwork(), upgrade = useUpgradeSheet();
  const reportUploadFailure = useUploadFailureReport({ isPaid, onChatError: errors.handleChatError, openUpgrade: upgrade.open });
  const offline = useOfflineRetry(chatId, { onShow: scroll.scrollToLatest });
  const ensureChatId = useEnsureChatId({
    chatId, selectedModel, draft, setChatId, setChatTitle: metadata.setChatTitle, router,
  });
  const imageGen = useChatImageGeneration({
    token, ensureChatId, editThread, visible: messages.some((m) => m.id === IMAGE_GEN_PENDING_ASSISTANT_ID), streaming: llmBusy, isPaid, isOffline, onOpenUpgrade: upgrade.open,
    onDayRefused: quotaNudge.markRefusedDay, onOfflineBlocked: offline.notifyOfflineBlocked,
    onScrollToLatest: scroll.scrollToLatest, newMessageCountRef: scroll.newMessageCountRef, t,
  });
  const streamActive = llmBusy || imageGen.generating;
  // Stop ends what is under way when it is tapped: a picture, the reply, and its error.
  const stopTurnRef = useLatestRef(() => { imageGen.cancel(); stopGeneration(); dismissChatError(); });
  const stopTurn = useCallback(() => stopTurnRef.current(), [stopTurnRef]);

  const routeLoader = useChatRouteLoader({
    token, routeChatId, routeHighlightMessage, view, router, draft, chatId, setChatId, editThread, messages,
    streaming: llmBusy, imageGenerating: imageGen.generating, stopGeneration: stopTurn, listRef: scroll.listRef,
    metadata, title, showActionBanner, t, followOpenedTurn: chat.followOpenedTurn,
  });
  const { historyPending, newerPage, jumpToLatest, preferLatest, highlightedMessageId, startNewChat } = routeLoader;
  const scrollToLatest = useScrollToLatest(newerPage, jumpToLatest, preferLatest, scroll.scrollToLatest);
  useScrollHoldForHighlight(scroll.holdForHighlight, highlightedMessageId !== null && !llmBusy);

  useChatStreamLifecycle({ streamActive, replySaving: finalizing, dismissChatError, dismissBusyNotice: errors.dismissBusyNotice,
    rejected: chat.rejectedSend, onRejectedSendChange: errors.handleRejectedSendChange });

  const send = useChatSend({
    token, chatId, chatLoading: historyPending, routeChatId, view, setChatId, setChatTitle: metadata.setChatTitle, router,
    draft, scroll,
    // A reply that is only saving (after `stream_end`) does not hold the next send.
    streaming: (streaming && !finalizing) || imageGen.generating,
    sendMessage: chat.sendMessage, sendStart: chat.sendStart, editThread, messages, selectedModel, updateUser,
    locationSwitch, t, onStreamBusy: errors.handleStreamBusy, onOfflineBlocked: offline.notifyOfflineBlocked, onOfflineQueued: offline.queueOfflineSend, isOffline, quotaBlocked: quotaNudge.outOfMessages,
    beforeSend: scrollToLatest,
    imageGenerating: imageGen.generating,
    onGenerateImage: (request) => void imageGen.submitPrompt(request), reportUploadFailure,
  });
  const { sendPhase, sendTappedLine } = send; useSendWaiting({ ...offline, isOffline, ready: !historyPending && !streamActive && sendPhase === "idle" });
  useReturnedDraft({ slot: draftReturn, chatId, settled: !streamActive && sendPhase === "idle", typing: composerActive, composer: send });
  const upload = useSendUpload();
  const composerWiring = useChatComposerWiring({
    token, user, routeChatId, chatId, selectedModel, send, scroll, scrollToLatest, ensureChatId, editThread, isOffline,
    openUpgrade: upgrade.open, t,
    onFirstReply: (id, userText) => void title.handleFirstReply({ // a call's chat, maybe off screen: its own line
      chatId: id ?? chatId, firstUserText: id && id !== chatId ? userText : firstUserText(messages), titleOnStream: false,
    }),
  });
  const { liveTalk } = composerWiring;

  useEffect(() => setActiveChatIdGlobal(chatId), [chatId]);
  useEffect(() => registerNewChat((opts) => {
    dismissChatError();
    startNewChat(opts);
  }), [startNewChat, dismissChatError]);

  const { regenerate: handleRegenerate, regenerating } = useChatRegenerate({
    token, messages, updateUser, locationSwitch, regenerateResponse: chat.regenerateResponse,
    beginRegenerateUi: chat.beginRegenerateUi, cancelRegenerateUi: chat.cancelRegenerateUi,
  });
  const retryChatError = useChatErrorRecovery({
    error: chatError,
    blocked: historyPending || streamActive || regenerating,
    dismiss: dismissChatError,
    retryRejectedSend: chat.retryRejectedSend,
    restoreRejectedAttachmentDraft: chat.restoreRejectedAttachmentDraft,
    restoreComposerDraft: send.restoreComposerDraft,
    regenerate: handleRegenerate,
    selectedModel, toLatest: newerPage ? scrollToLatest : null,
  });
  const messageList = useChatMessageList({
    messages, streaming, finalizing, selectedModel, highlightedMessageId, sendingMessageId: chat.sendingMessageId, hasMoreNewer: Boolean(newerPage),
    setMenuVisible: chatActions.setMenuVisible, regenerateResponse: handleRegenerate, regenerating,
    handleFeedback: chatActions.handleFeedback,
    onSelectSuggestion: user?.follow_up_suggestions_enabled === false ? undefined : sendTappedLine,
    imageGenerating: imageGen.generating, onRetryImageGen: imageGen.retry,
  });
  const layout = useChatLayoutMetrics({
    insetsTop: insets.top, insetsBottom: insets.bottom, windowHeight, fontScale,
    keyboardHeight: keyboard.keyboardHeight, composerHeight: COMPOSER_HEIGHT + composerWiring.composerInputExtra,
    attachmentExtra: composerAttachmentExtra(send.pendingAttachment), mathBarExtra: composerWiring.mathChromeExtra,
    messagesLength: messages.length, streaming: streamActive, lastMessageId: messages[messages.length - 1]?.id,
  });

  const menuOverlayOpen = isComposerMenuOverlayOpen(send.attachSheetOpen);
  const menuAnchorRef = useRef<HostInstance>(null);
  const bodyProps = useChatScreenBodyProps({
    styles: s, theme: C, routeChatId, insetsTop: insets.top, router, layout, keyboard, scroll, scrollToLatest,
    messages, chatTitle: metadata.chatTitle, titleGenerating: title.titleGenerating,
    routeLoader, messageList, chatActions, menuOverlayOpen, menuAnchorRef,
    handleSend: send.handleSend, wiring: composerWiring, quotaNudge, errors, retryChatError, upgrade, isPaid,
    isOffline, onOfflineBlocked: offline.notifyOfflineTap, offlineFoot: offline.offlineFoot, quotaBlocked: quotaNudge.outOfMessages, streaming: streamActive, replySaving: finalizing, sendBusy: historyPending || sendPhase !== "idle",
    sendStatus: sendStatusLine(sendPhase, upload, t), stopGeneration: stopTurn,
    liveTalkActive: liveTalk.visible,
  });
  useWelcomePlans({ user, busy: streamActive || regenerating, usageReady: quotaNudge.usageReady, outOfCredit: quotaNudge.outOfMessages || chatError?.outOfMessages === true, open: upgrade.open });

  if (!token) return null;

  const menuLiveTalk = liveTalkFromMenu(composerWiring.voice.onLiveTalkPress, offline.notifyOfflineTap, { streaming: streamActive, callUp: liveTalk.visible, historyPending, sendPhase, attachPicking: composerWiring.attachments.attachPicking, voiceRecording: composerWiring.voice.voiceRecording, voiceTranscribing: composerWiring.voice.voiceTranscribing, offline: isOffline });
  return (
    <ChatReplyProviders saveEmailDraft={chatActions.handleSaveEmailDraft} send={sendTappedLine} busy={streamActive || regenerating}>
      <View style={{ flex: 1 }}>
        <ChatScreenBody {...bodyProps} />
        <LazyLiveTalkOverlay
          visible={liveTalk.visible}
          call={liveTalk}
          headerInset={layout.headerInset}
          bottomInset={idleComposerBottomPad}
        />

        <ChatScreenMenuSheets menuAnchorRef={menuAnchorRef} {...chatMenuSheetProps(chatActions, metadata, menuLiveTalk)} />
      </View>
    </ChatReplyProviders>
  );
}

export default function HomeScreen() {
  const navigation = useNavigation();
  const focused = useIsFocused();
  return (
    <AndroidBackScreen isOnTop={navigation.isFocused}>
      <DrawerShell>
        <ComposerDraftProvider>
          <PictureScreenActive.Provider value={focused}><ChatScreen /></PictureScreenActive.Provider>
        </ComposerDraftProvider>
      </DrawerShell>
    </AndroidBackScreen>
  );
}
