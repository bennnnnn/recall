import type { SharedValue } from "react-native-reanimated";
import React from "react";
import { Text } from "react-native";
import { render, renderHook } from "@testing-library/react-native";

import { DrawerProvider } from "@/contexts/DrawerContext";

import { useChatScreenBodyProps } from "@/features/chat/hooks/useChatScreenBodyProps";
import type { Message } from "@/lib/api";
import { lightTheme } from "@/lib/theme/colors";

// One shared value for the screen's life, as the voice hook keeps it.
const METER = { value: 0.12 } as SharedValue<number>;

const mockChatHeader = jest.fn();

jest.mock("@/features/chat/components/ChatHeader", () => ({
  ChatHeader: () => {
    mockChatHeader();
    return null;
  },
}));

jest.mock("@/features/chat/drawer/drawer", () => ({
  openDrawer: jest.fn(),
}));

const message: Message = {
  id: "message-1",
  role: "assistant",
  content: "Hello",
  model: "free-chat",
  created_at: "2026-09-19T00:00:00Z",
};

const renderItem = jest.fn(({ item }: { item: Message }) => <Text>{item.content}</Text>);
const loadOlderMessages = jest.fn(async () => undefined);
const setOlderSeen = jest.fn();
const setSeenRows = jest.fn();
const handleScroll = jest.fn();
const handleScrollEnd = jest.fn();
const handleSend = jest.fn();
const scrollToLatest = jest.fn();
const dismissActionBanner = jest.fn();
const showActionBanner = jest.fn();
const attachPastedText = jest.fn(() => true);
const startNewChat = jest.fn();
const setMenuVisible = jest.fn();
const closeAttachSheet = jest.fn();
const removePendingAttachment = jest.fn();
const handlePickAttachment = jest.fn();
const handleAttachmentSheetSelect = jest.fn(async () => undefined);
const closeMathScanner = jest.fn();
const handleMathScanCaptured = jest.fn();
const quotaDismiss = jest.fn();
const retryChatError = jest.fn();
const dismissChatError = jest.fn();
const stopGeneration = jest.fn();
const toggleVoiceInput = jest.fn(async () => undefined);
const onOfflineBlocked = jest.fn();
const cancelVoiceInput = jest.fn();
const sendVoiceTake = jest.fn(async () => undefined);
const openLiveTalk = jest.fn();
const openMathScanner = jest.fn();
const handleMathChromeHeight = jest.fn();
const handleInputFrameExtra = jest.fn();
const handleHeaderHeightChange = jest.fn();
const handleBannerExtraChange = jest.fn();
const openUpgrade = jest.fn();
const closeUpgrade = jest.fn();
const styles = {} as never;
const listRef = { current: null };
const menuAnchorRef = { current: null };
const listBottomPadRef = { current: 0 };
const keyboardLift = { value: 0 } as never;

function useHarness(
  streaming: boolean, messages: Message[], replySaving = false, isOffline = false, isPaid = false, outOfMessages = false, refused = outOfMessages, call?: { up: boolean; docked: boolean },
) {
  const bodyProps = useChatScreenBodyProps({
    styles,
    theme: lightTheme,
    routeChatId: "chat-1",
    insetsTop: 24,
    layout: {
      headerMinimumHeight: 72,
      headerInset: 100,
      onHeaderHeightChange: handleHeaderHeightChange,
      onBannerExtraChange: handleBannerExtraChange,
      listBottomPad: 104,
      restingComposerClearance: 96,
      restingListBottomPad: 104,
      emptyHeight: 500,
    },
    keyboard: { keyboardLift },
    scroll: {
      listRef,
      listBottomPadRef,
      showScrollToBottom: false,
      scrollAwayCount: 0,
      handleScroll,
      handleScrollEnd,
    },
    scrollToLatest,
    messages,
    chatTitle: "Trip",
    titleGenerating: false,
    routeLoader: {
      startNewChat,
      hasMoreOlder: false,
      loadingOlder: false,
      newerPage: null,
      chatLoading: false,
      loadOlderMessages,
      setOlderSeen,
      setSeenRows,
    },
    messageList: { headerTitleLabel: "Trip", renderItem },
    chatActions: { setMenuVisible, actionBanner: null, dismissActionBanner, showActionBanner },
    menuOverlayOpen: false,
    menuAnchorRef,
    handleSend,
    wiring: {
      attachments: {
        attachSheetOpen: false,
        closeAttachSheet,
        attachPicking: false,
        pendingAttachment: null,
        removePendingAttachment,
        attachPastedText,
        handlePickAttachment,
        handleAttachmentSheetSelect,
        mathScannerOpen: false,
        closeMathScanner,
        handleMathScanCaptured,
        onOpenMathScanner: openMathScanner,
        onMathChromeHeightChange: handleMathChromeHeight,
        onInputFrameExtraChange: handleInputFrameExtra,
        attachSheetLift: 0,
      },
      voice: {
        voiceAvailable: true,
        voiceRecording: false,
        voiceTranscribing: false,
        voiceSending: false,
        voiceMeterLevel: METER,
        toggleVoiceInput,
        sendVoiceTake,
        cancelVoiceInput,
        onLiveTalkPress: openLiveTalk,
      },
    },
    quotaNudge: {
      show: false,
      label: "",
      outLabel: "chat.quota_exceeded_free",
      dismiss: quotaDismiss,
      outOfMessages,
    },
    errors: {
      chatError: call ? { kind: "generic", message: "chat.model_unavailable" } : refused ? { kind: "quota", message: "chat.quota_exceeded_free", outOfMessages: true } : null,
      dismissChatError,
    },
    retryChatError,
    upgrade: { visible: false, source: "other", open: openUpgrade, close: closeUpgrade },
    isPaid,
    isOffline,
    onOfflineBlocked,
    offlineFoot: null,
    liveTalkActive: call?.up, liveTalkDocked: call?.docked,
    streaming,
    replySaving,
    sendBusy: false,
    stopGeneration,
  });
  return { bodyProps };
}

describe("useChatScreenBodyProps", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it("keeps unaffected groups and FlashList callbacks stable while streaming changes", async () => {
    const firstMessages = [message];
    const { result, rerender } = await renderHook(
      ({ streaming, messages }: { streaming: boolean; messages: Message[] }) => useHarness(streaming, messages),
      { initialProps: { streaming: false, messages: firstMessages } },
    );
    const initial = result.current.bodyProps;
    expect(initial.list.onOlderSeen).toBe(setOlderSeen);
    expect(initial.list.onRowsSeen).toBe(setSeenRows);
    const initialListCallbacks = {
      renderItem: initial.list.renderItem,
      onLoadOlder: initial.list.onLoadOlder,
      onScroll: initial.list.onScroll,
      onScrollEnd: initial.list.onScrollEnd,
    };

    await rerender({ streaming: true, messages: firstMessages });
    const streaming = result.current.bodyProps;

    expect(streaming.layout).toBe(initial.layout);
    expect(streaming.list).toBe(initial.list);
    expect(streaming.chrome).toBe(initial.chrome);
    expect(streaming.sheets).toBe(initial.sheets);
    expect(streaming.composer).not.toBe(initial.composer);
    expect(streaming.composer.streaming).toBe(true);
    expect({
      renderItem: streaming.list.renderItem,
      onLoadOlder: streaming.list.onLoadOlder,
      onScroll: streaming.list.onScroll,
      onScrollEnd: streaming.list.onScrollEnd,
    }).toEqual(initialListCallbacks);

    await rerender({ streaming: true, messages: firstMessages });
    expect(result.current.bodyProps).toBe(streaming);
  });

  it("hands the composer the paste writer and the chat's banner", async () => {
    const { result } = await renderHook(() => useHarness(false, [message]));
    expect(result.current.bodyProps.composer.onPasteAsFile).toBe(attachPastedText);
    expect(result.current.bodyProps.composer.onNotice).toBe(showActionBanner);
  });

  // Offline, the mic says why (the notice with Retry) instead of doing nothing.
  it("routes the mic to the offline notice while offline", async () => {
    const online = await renderHook(() => useHarness(false, [message]));
    expect(online.result.current.bodyProps.composer.onVoicePress).toBe(toggleVoiceInput);
    const offline = await renderHook(() => useHarness(false, [message], false, true));
    expect(offline.result.current.bodyProps.composer.onVoicePress).toBe(onOfflineBlocked);
    // A take's Send still ends the take offline: its words stay, and the send says why.
    expect(offline.result.current.bodyProps.composer.onSendVoice).toBe(sendVoiceTake);
  });

  it("tells the composer when the reply is only saving, so Send is offered then", async () => {
    const { result, rerender } = await renderHook(
      ({ replySaving }: { replySaving: boolean }) => useHarness(true, [message], replySaving),
      { initialProps: { replySaving: false } },
    );
    expect(result.current.bodyProps.composer.replySaving).toBe(false);
    await rerender({ replySaving: true });
    expect(result.current.bodyProps.composer).toMatchObject({ streaming: true, replySaving: true });
  });

  it("wires the composer's remove button to the discarding remove, not a bare clear", async () => {
    const { result } = await renderHook(() => useHarness(false, [message]));
    result.current.bodyProps.composer.onRemoveAttachment();
    expect(removePendingAttachment).toHaveBeenCalledTimes(1);
  });

  it("updates only the list group when the message collection changes", async () => {
    const firstMessages = [message];
    const { result, rerender } = await renderHook(
      ({ messages }: { messages: Message[] }) => useHarness(false, messages),
      { initialProps: { messages: firstMessages } },
    );
    const initial = result.current.bodyProps;
    const nextMessages = [
      ...firstMessages,
      { ...message, id: "message-2", content: "Streaming token" },
    ];

    await rerender({ messages: nextMessages });
    const updated = result.current.bodyProps;

    expect(updated.layout).toBe(initial.layout);
    expect(updated.list).not.toBe(initial.list);
    expect(updated.list.messages).toBe(nextMessages);
    expect(updated.list.renderItem).toBe(initial.list.renderItem);
    expect(updated.composer).toBe(initial.composer);
    expect(updated.chrome).toBe(initial.chrome);
    expect(updated.sheets).toBe(initial.sheets);
  });

  // Review of #3069: out for the day, the line is in the chat and the quota error is not a banner.
  it("moves a used-up day into the chat: no banner, no quota error, the line's own words", async () => {
    const { result } = await renderHook(() => useHarness(false, [message], false, false, false, true));
    const { chrome } = result.current.bodyProps;
    expect(chrome.quotaOut).toBe(true);
    expect(chrome.quotaNudgeVisible).toBe(false);
    expect(chrome.chatError).toBeNull();
    expect(chrome.quotaOutLabel).toBe("chat.quota_exceeded_free");
  });

  it("shows a refusal in the chat on its first render, before the day effect runs", async () => {
    const { result } = await renderHook(() => useHarness(false, [], false, false, false, false, true));
    expect(result.current.bodyProps.chrome).toMatchObject({ quotaOut: true, quotaNudgeVisible: false, chatError: null });
  });

  it("opens the plans as 'quota' from the nudge and 'other' from an error, whatever the press hands it", async () => {
    const { result } = await renderHook(() => useHarness(false, [message]));
    const { chrome } = result.current.bodyProps;
    const press = { nativeEvent: {} };
    (chrome.onQuotaUpgrade as (event: unknown) => void)(press);
    expect(quotaDismiss).toHaveBeenCalledTimes(1);
    expect(openUpgrade).toHaveBeenLastCalledWith("quota");
    (chrome.onUpgrade as (event: unknown) => void)(press);
    expect(openUpgrade).toHaveBeenLastCalledWith("other");
  });

  // Review of #2835: a paid plan has nothing to upgrade to; its banner only says why Send is off.
  it("gives a paid plan's banner no upgrade", async () => {
    const { result } = await renderHook(() => useHarness(false, [message], false, false, true));
    expect(result.current.bodyProps.chrome.onQuotaUpgrade).toBeUndefined();
  });

  it("hands the sheets the plans sheet's state and its close", async () => {
    const { result } = await renderHook(() => useHarness(false, [message]));
    expect(result.current.bodyProps.sheets).toMatchObject({
      upgradeVisible: false, upgradeSource: "other", onCloseUpgrade: closeUpgrade,
    });
  });

  it("shows no header and no error to retry during a live talk call, and has them back after", async () => {
    const { result, rerender } = await renderHook(
      ({ up }: { up: boolean }) => useHarness(false, [message], false, false, false, false, false, { up, docked: up }),
      { initialProps: { up: true } },
    );
    expect(result.current.bodyProps.list.header).toBeNull();
    expect(result.current.bodyProps.chrome.chatError).toBeNull();
    await rerender({ up: false });
    expect(result.current.bodyProps.list.header).not.toBeNull();
    expect(result.current.bodyProps.chrome.chatError).toMatchObject({ message: "chat.model_unavailable" });
  });

  it("hides header chrome while the drawer is open without dropping the measured list inset", async () => {
    const { result } = await renderHook(() => useHarness(false, [message]));
    const header = result.current.bodyProps.list.header;

    const view = await render(<DrawerProvider isOpen={false}>{header}</DrawerProvider>);
    expect(mockChatHeader).toHaveBeenCalledTimes(1);

    // The same header element: it reads the drawer itself, so nothing rebuilds it.
    await view.rerender(<DrawerProvider isOpen>{header}</DrawerProvider>);
    expect(mockChatHeader).toHaveBeenCalledTimes(1);
    expect(result.current.bodyProps.list.header).toBe(header);
    // The list's start passes through as the layout metrics gave it.
    expect(result.current.bodyProps.layout.headerInset).toBe(100);
    // The banner's height reaches the layout metrics through here (#2954 review).
    expect(result.current.bodyProps.layout.onBannerExtraChange).toBe(handleBannerExtraChange);

    await view.rerender(<DrawerProvider isOpen={false}>{header}</DrawerProvider>);
    expect(mockChatHeader).toHaveBeenCalledTimes(2);
  });
});
