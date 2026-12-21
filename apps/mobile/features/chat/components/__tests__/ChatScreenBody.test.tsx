import type { SharedValue } from "react-native-reanimated";
import React, { useMemo } from "react";
import { Text } from "react-native";
import { act, fireEvent, render } from "@testing-library/react-native";

import { DrawerProvider } from "@/contexts/DrawerContext";

import {
  ChatScreenBody,
  type ChatScreenBodyProps,
} from "@/features/chat/components/ChatScreenBody";
import { useChatLayoutMetrics } from "@/features/chat/hooks/useChatLayoutMetrics";
import { CHAT_FLOAT_GAP } from "@/features/chat/model/composerLogic";
import type { Message } from "@/lib/api";
import { lightTheme } from "@/lib/theme/colors";

const mockChatMessageList = jest.fn();
const sendVoiceTake = jest.fn();
const cancelVoiceInput = jest.fn();
const mockChatComposer = jest.fn();
const mockAttachmentSourceSheet = jest.fn();
const mockScrollFab = jest.fn();
const mockActionBanner = jest.fn();
const mockQuotaNudge = jest.fn();
const mockInlineError = jest.fn();
const mockReadAloudPlayer = jest.fn();
let mockReadAloudShowing = false;
jest.mock("@/features/speech/components/ReadAloudPlayer", () => ({
  READ_ALOUD_PLAYER_HEIGHT: 40,
  useReadAloudShowing: () => mockReadAloudShowing,
  ReadAloudPlayer: (props: unknown) => { mockReadAloudPlayer(props); return null; },
}));

// Memoized like the real list, so a test sees when the body hands it new props.
let mockNetworkStatus = "online";
jest.mock("expo-router", () => ({ useIsFocused: () => true }));
jest.mock("@/contexts/NetworkContext", () => ({
  useNetwork: () => ({ status: mockNetworkStatus, isOffline: mockNetworkStatus !== "online" }),
}));
jest.mock("@/features/chat/components/ChatMessageList", () => {
  const { memo } = jest.requireActual("react") as typeof import("react");
  const { View: MockView } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    ChatMessageList: memo(function MockChatMessageList(props: {
      messages: Message[];
      renderItem: (info: {
        item: Message;
        index: number;
        target: "Cell";
        extraData: unknown;
      }) => React.ReactElement | null;
    }) {
      mockChatMessageList(props);
      return (
        <MockView testID="message-list">
          {props.messages[0]
            ? props.renderItem({
                item: props.messages[0],
                index: 0,
                target: "Cell",
                extraData: undefined,
              })
            : null}
        </MockView>
      );
    }),
  };
});

jest.mock("@/features/chat/components/ChatComposer", () => ({
  ChatComposer: (props: { streaming: boolean; visible: boolean }) => {
    const { View: MockView } = jest.requireActual("react-native") as typeof import("react-native");
    mockChatComposer(props);
    if (!props.visible) return null;
    return <MockView testID={props.streaming ? "composer-streaming" : "composer-idle"} />;
  },
}));

jest.mock("@/features/chat/context/StreamingDraftContext", () => ({
  StreamingDraftProvider: ({ children }: { children: React.ReactNode }) => children,
}));

jest.mock("@/ui/feedback/ActionBanner", () => ({
  ActionBanner: (props: unknown) => {
    mockActionBanner(props);
    return null;
  },
}));
jest.mock("@/features/attachments/components/AttachmentSourceSheet", () => ({
  AttachmentSourceSheet: (props: { visible?: boolean }) => {
    const { View: MockView } = jest.requireActual("react-native") as typeof import("react-native");
    mockAttachmentSourceSheet(props);
    return props.visible ? <MockView testID="attach-sheet" accessible /> : null;
  },
}));
jest.mock("@/features/scanner/components/MathEquationScanner", () => ({
  MathEquationScanner: () => null,
}));
jest.mock("@/features/billing/components/UpgradeSheet", () => ({ UpgradeSheet: () => null }));
jest.mock("@/features/chat/components/HomeFoot", () => ({ HomeFoot: () => null }));
// The waiting message's bubble is the sent message's own body (`UserMessageContent`'s tests).
jest.mock("@/features/chat/components/UserMessageContent", () => {
  const { Text } = jest.requireActual<typeof import("react-native")>("react-native");
  return { UserMessageContent: ({ message }: { message: { content: string } }) => <Text>{message.content}</Text> };
});
jest.mock("@/features/chat/components/ChatInlineError", () => ({
  ChatInlineError: (props: unknown) => {
    mockInlineError(props);
    return null;
  },
}));
jest.mock("@/features/chat/components/ChatQuotaNudge", () => ({
  ChatQuotaNudge: (props: unknown) => {
    mockQuotaNudge(props);
    return null;
  },
}));
jest.mock("@/features/chat/components/ChatScrollFab", () => ({
  ChatScrollFab: (props: unknown) => {
    mockScrollFab(props);
    return null;
  },
}));

const noop = jest.fn();
const message: Message = {
  id: "message-1",
  role: "assistant",
  content: "Hello",
  model: "free-chat",
  created_at: "2026-09-19T00:00:00Z",
};
const listScroll = {
  onContentSizeChange: jest.fn(),
  onListLayout: jest.fn(),
  onLayoutCommit: jest.fn(),
  onReaderScrollBegin: jest.fn(),
  onReaderDragBegin: jest.fn(),
  onReaderScrollEndDrag: jest.fn(),
  onReaderTouchStart: jest.fn(),
  onReaderTouchEnd: jest.fn(),
  hidden: false,
};
const renderItem = jest.fn(({ item }: { item: Message }) => <Text>{item.content}</Text>);
const onScroll = jest.fn();
const onScrollEnd = jest.fn();
const onLoadOlder = jest.fn();
const keyboardLift = { value: 0 } as never;

const baseProps: ChatScreenBodyProps = {
  layout: {
    styles: { container: {} } as never,
    theme: lightTheme,
    restingComposerClearance: 96,
    headerInset: 72,
    restingListBottomPad: 104,
    listBottomPad: 104,
    keyboardLift,
    emptyHeight: 500,
  },
  list: {
    listRef: { current: null },
    messages: [message],
    hasMoreOlder: false,
    loadingOlder: false,
    newerPage: null,
    chatLoading: false,
    routeChatId: "chat-1",
    renderItem,
    onLoadOlder,
    onOlderSeen: jest.fn(),
    onScroll,
    onScrollEnd,
    scroll: listScroll,
    header: null,
  },
  composer: {
    streaming: false,
    replySaving: false,
    attachPicking: false,
    sendBusy: false,
    pendingAttachment: null,
    onRemoveAttachment: noop,
    onPickAttachment: noop,
    onSend: noop,
    onStop: noop,
    isOffline: false,
    voiceAvailable: true,
    voiceRecording: false,
    voiceTranscribing: false,
    voiceMeterLevel: { value: 0.12 } as SharedValue<number>,
    onSendVoice: sendVoiceTake,
    onCancelVoice: cancelVoiceInput,
  },
  chrome: {
    actionBanner: null,
    onDismissActionBanner: noop,
    showScrollToBottom: false,
    scrollAwayCount: 0,
    onScrollToLatest: noop,
    quotaNudgeVisible: false,
    quotaOut: false,
    quotaOutLabel: "",
    quotaLabel: "",
    onQuotaUpgrade: noop,
    onQuotaDismiss: noop,
    chatError: null,
    isPaid: false,
    onUpgrade: noop,
    onRetryChatError: noop,
    onChangeModel: noop,
    onDismissChatError: noop,
  },
  sheets: {
    attachSheetOpen: false,
    onCloseAttachSheet: noop,
    onAttachmentSource: noop,
    mathScannerOpen: false,
    onCloseMathScanner: noop,
    onMathScanCaptured: noop,
    upgradeVisible: false,
    onCloseUpgrade: noop,
  },
};

describe("ChatScreenBody", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it("renders the grouped screen contract and forwards stable list callbacks", async () => {
    const { getByText, getByTestId, rerender } = await render(
      <ChatScreenBody {...baseProps} />,
    );

    expect(getByText("Hello")).toBeTruthy();
    expect(getByTestId("composer-idle")).toBeTruthy();
    expect(mockChatMessageList).toHaveBeenLastCalledWith(
      expect.objectContaining({
        renderItem,
        onLoadOlder,
        onOlderSeen: baseProps.list.onOlderSeen,
        onScroll,
        onScrollEnd,
        scroll: listScroll,
        headerInset: 72,
      }),
    );

    await rerender(
      <ChatScreenBody
        {...baseProps}
        composer={{ ...baseProps.composer, streaming: true }}
      />,
    );

    expect(getByTestId("composer-streaming")).toBeTruthy();
    expect(mockAttachmentSourceSheet).toHaveBeenLastCalledWith(
      expect.objectContaining({ visible: false }),
    );
    // With the math keyboard down the sheet sits on the bottom edge, over the composer: no lift.
    expect(mockAttachmentSourceSheet.mock.calls.at(-1)?.[0].bottomOffset).toBeUndefined();
    expect(mockChatMessageList).toHaveBeenLastCalledWith(
      expect.objectContaining({
        renderItem,
        onLoadOlder,
        onOlderSeen: baseProps.list.onOlderSeen,
        onScroll,
        onScrollEnd,
      }),
    );
  });

  // Review of #3165: the list keeps its resting pad, but a block behind the keyboard is unseen.
  it("gives the list the resting pad to lay out by and the live pad to see by", async () => {
    const layout = { ...baseProps.layout, listBottomPad: 380 };
    await render(<ChatScreenBody {...baseProps} layout={layout} />);
    expect(mockChatMessageList.mock.lastCall?.[0]).toMatchObject({ listBottomPad: 104, seenBottomPad: 380 });
  });

  // Review of #3173: the maths scanner and the plans page are full-screen sheets over a chat that
  // stays focused: the thread is told nobody sees it.
  it.each(["mathScannerOpen", "upgradeVisible"] as const)("tells the thread it is unseen under %s", async (sheet) => {
    await render(<ChatScreenBody {...baseProps} />);
    expect(mockChatMessageList.mock.lastCall?.[0]).toMatchObject({ obscured: false });
    await render(<ChatScreenBody {...baseProps} sheets={{ ...baseProps.sheets, [sheet]: true }} />);
    expect(mockChatMessageList.mock.lastCall?.[0]).toMatchObject({ obscured: true });
  });

  const quotaOutLabel = "You've used up your free messages for today. Upgrade for more, or come back after midnight.";

  // The owner, 2026-12-14: the day's messages used up are said in the chat, where the next
  // reply would appear, with Upgrade on Free; never a banner over the chat.
  it("says the day's messages are used up under the thread, with Upgrade", async () => {
    const onQuotaUpgrade = jest.fn();
    const out = { ...baseProps.chrome, quotaOut: true, quotaOutLabel, onQuotaUpgrade };
    await render(<ChatScreenBody {...baseProps} chrome={out} />);
    const footer = mockChatMessageList.mock.lastCall?.[0].footer;
    const view = await render(<>{footer}</>);
    expect(view.getByTestId("chat-quota-reply")).toBeTruthy();
    expect(view.getByText(quotaOutLabel)).toBeTruthy();
    fireEvent.press(view.getByTestId("chat-quota-reply-upgrade"));
    expect(onQuotaUpgrade).toHaveBeenCalledTimes(1);
  });

  // Review of #3069: an empty chat draws its home, and a footer would fall below the composer.
  it("says it on an empty chat's home, not in a footer under it", async () => {
    const out = { ...baseProps.chrome, quotaOut: true, quotaOutLabel };
    await render(<ChatScreenBody {...baseProps} list={{ ...baseProps.list, messages: [] }} chrome={out} />);
    const { emptyReply, homeFoot, footer } = mockChatMessageList.mock.lastCall?.[0] ?? {};
    expect((await render(<>{emptyReply}</>)).getByTestId("chat-quota-reply")).toBeTruthy();
    expect((await render(<>{homeFoot}</>)).queryByTestId("chat-quota-reply")).toBeNull();
    expect((await render(<>{footer}</>)).queryByTestId("chat-quota-reply")).toBeNull();
  });

  // The owner, 2026-12-18, after ChatGPT: nothing shows until a send is tried; then the message
  // waits at the thread's end with "Waiting to send" and a card saying why, with Retry.
  it("says a message waiting for the connection at the thread's end", async () => {
    const onRetry = jest.fn();
    const offlineFoot = { text: "Hi", cardKey: "chat.offline_card", checking: false, onRetry };
    await render(<ChatScreenBody {...baseProps} chrome={{ ...baseProps.chrome, offlineFoot }} />);
    const { footer } = mockChatMessageList.mock.lastCall?.[0] ?? {};
    const foot = await render(<>{footer}</>);
    // Drawn as the sent message will be (its body and column), "Waiting to send" under it.
    expect(foot.getByTestId("chat-offline-waiting-text")).toHaveTextContent(/Hi/);
    expect(foot.getByText("chat.offline_waiting")).toBeTruthy();
    expect(foot.getByTestId("chat-offline-card").props.children).toBe("chat.offline_card");
    fireEvent.press(foot.getByTestId("chat-offline-retry"));
    expect(onRetry).toHaveBeenCalled();
  });

  it("shows a message that only waits for the chat with no card", async () => {
    const offlineFoot = { text: "Hi", cardKey: null, checking: false, onRetry: jest.fn() };
    await render(<ChatScreenBody {...baseProps} chrome={{ ...baseProps.chrome, offlineFoot }} />);
    const { footer } = mockChatMessageList.mock.lastCall?.[0] ?? {};
    const foot = await render(<>{footer}</>);
    expect(foot.getByTestId("chat-offline-waiting-text")).toBeTruthy();
    expect(foot.queryByTestId("chat-offline-card")).toBeNull();
  });

  it("says it on an empty chat as its reply, and says nothing online", async () => {
    const offlineFoot = { cardKey: "chat.unreachable_card", checking: false, onRetry: jest.fn() };
    await render(
      <ChatScreenBody {...baseProps} list={{ ...baseProps.list, messages: [] }} chrome={{ ...baseProps.chrome, offlineFoot }} />,
    );
    const { emptyReply } = mockChatMessageList.mock.lastCall?.[0] ?? {};
    expect((await render(<>{emptyReply}</>)).getByTestId("chat-offline-card").props.children).toBe("chat.unreachable_card");
    await render(<ChatScreenBody {...baseProps} />);
    const online = mockChatMessageList.mock.lastCall?.[0] ?? {};
    expect((await render(<>{online.footer}</>)).queryByTestId("chat-offline-foot")).toBeNull();
  });

  // The bar while dictating: its Send and Cancel reach the composer (a dropped prop left a
  // Send that looked live and did nothing).
  it("hands the composer the take's Send and Cancel", async () => {
    await render(<ChatScreenBody {...baseProps} />);
    expect(mockChatComposer).toHaveBeenLastCalledWith(
      expect.objectContaining({ onSendVoice: sendVoiceTake, onCancelVoice: cancelVoiceInput }),
    );
  });

  it("shows a busy Send, not Stop, while a send is on its way", async () => {
    const { getByTestId } = await render(
      <ChatScreenBody
        {...baseProps}
        composer={{ ...baseProps.composer, streaming: true, sendBusy: true }}
      />,
    );
    expect(getByTestId("composer-idle")).toBeTruthy();
    expect(mockChatComposer).toHaveBeenLastCalledWith(expect.objectContaining({ streaming: false, sendBusy: true }));
  });

  it("offers Send, not Stop, once the reply's text is in and only its save is left", async () => {
    const { getByTestId } = await render(
      <ChatScreenBody
        {...baseProps}
        composer={{ ...baseProps.composer, streaming: true, replySaving: true }}
      />,
    );
    expect(getByTestId("composer-idle")).toBeTruthy();
  });

  it("lays the list out at rest and lets the keyboard spacer and lifted chrome follow the keyboard", async () => {
    await render(
      <ChatScreenBody
        {...baseProps}
        chrome={{ ...baseProps.chrome, showScrollToBottom: true, actionBanner: { message: "Saved" } }}
      />,
    );

    const listProps = mockChatMessageList.mock.calls.at(-1)?.[0];
    expect(listProps).toEqual(expect.objectContaining({ listBottomPad: 104 }));
    expect(listProps.footer.props).toEqual({ lift: keyboardLift });
    expect(mockScrollFab).toHaveBeenLastCalledWith(
      expect.objectContaining({ visible: true, bottomOffset: 104, lift: keyboardLift }),
    );
    expect(mockActionBanner).toHaveBeenLastCalledWith(
      expect.objectContaining({ bottomOffset: 108, lift: keyboardLift }),
    );
  });

  // The home's foot gets the scanner opener, and knows the maths pad is open (its height is
  // the attach sheet's lift), so the first-run starters step aside for it.
  it("hands the home's foot the scanner and whether the maths pad is open", async () => {
    const onOpenMathScanner = jest.fn();
    const composer = { ...baseProps.composer, onOpenMathScanner };
    await render(<ChatScreenBody {...baseProps} composer={composer} />);
    expect(mockChatMessageList.mock.calls.at(-1)?.[0].homeFoot.props).toEqual({
      onOpenScanner: onOpenMathScanner,
      padOpen: false,
    });
    await render(
      <ChatScreenBody {...baseProps} composer={composer} sheets={{ ...baseProps.sheets, attachSheetLift: 320 }} />,
    );
    expect(mockChatMessageList.mock.calls.at(-1)?.[0].homeFoot.props.padOpen).toBe(true);
  });

  // The offline notice over the composer carries its Retry through to the toast.
  it("hands the notice's Retry button to the toast", async () => {
    const retry = { label: "common.retry", onPress: jest.fn() };
    await render(
      <ChatScreenBody
        {...baseProps}
        chrome={{
          ...baseProps.chrome,
          actionBanner: { message: "common.no_internet", icon: "cloud-off", tone: "warning", action: retry },
        }}
      />,
    );
    expect(mockActionBanner).toHaveBeenLastCalledWith(
      expect.objectContaining({ message: "common.no_internet", tone: "warning", action: retry }),
    );
  });

  it("steps the composer and the chrome aside while the drawer is open, without new props", async () => {
    const props = {
      ...baseProps,
      chrome: { ...baseProps.chrome, showScrollToBottom: true },
      sheets: { ...baseProps.sheets, attachSheetOpen: true },
    };
    const view = await render(
      <DrawerProvider isOpen={false}>
        <ChatScreenBody {...props} />
      </DrawerProvider>,
    );
    // Under the attach sheet the composer is drawn, but a screen reader skips it.
    expect(view.getByTestId("composer-idle", { includeHiddenElements: true })).toBeTruthy();
    expect(mockScrollFab).toHaveBeenLastCalledWith(expect.objectContaining({ visible: true }));
    expect(mockAttachmentSourceSheet).toHaveBeenLastCalledWith(expect.objectContaining({ visible: true }));
    const listRenders = mockChatMessageList.mock.calls.length;

    await view.rerender(
      <DrawerProvider isOpen>
        <ChatScreenBody {...props} />
      </DrawerProvider>,
    );
    expect(view.queryByTestId("composer-idle")).toBeNull();
    expect(mockScrollFab).toHaveBeenLastCalledWith(expect.objectContaining({ visible: false }));
    expect(mockAttachmentSourceSheet).toHaveBeenLastCalledWith(expect.objectContaining({ visible: false }));
    // The thread itself is untouched by the drawer.
    expect(mockChatMessageList).toHaveBeenCalledTimes(listRenders);
  });

  // VoiceOver and TalkBack still reached the chat, its header and the composer behind the attach
  // sheet (iPhone 17 Pro Max Simulator, 2026-11-08): it is drawn in the screen, not a Modal.
  it("hides the chat from a screen reader while the attach sheet is up, and only the chat", async () => {
    const view = await render(<ChatScreenBody {...baseProps} />);
    expect(view.getByText("Hello")).toBeTruthy();
    expect(view.getByTestId("composer-idle")).toBeTruthy();

    await view.rerender(<ChatScreenBody {...baseProps} sheets={{ ...baseProps.sheets, attachSheetOpen: true }} />);
    expect(view.queryByText("Hello")).toBeNull();
    expect(view.queryByTestId("composer-idle")).toBeNull();
    expect(view.getByText("Hello", { includeHiddenElements: true })).toBeTruthy();
    expect(view.getByTestId("attach-sheet")).toBeTruthy();

    await view.rerender(<ChatScreenBody {...baseProps} />);
    expect(view.getByText("Hello")).toBeTruthy();
  });

  it("closes the math scanner when the drawer opens over it", async () => {
    const onCloseMathScanner = jest.fn();
    const props = { ...baseProps, sheets: { ...baseProps.sheets, mathScannerOpen: true, onCloseMathScanner } };
    const view = await render(
      <DrawerProvider isOpen={false}>
        <ChatScreenBody {...props} />
      </DrawerProvider>,
    );
    expect(onCloseMathScanner).not.toHaveBeenCalled();

    await view.rerender(
      <DrawerProvider isOpen>
        <ChatScreenBody {...props} />
      </DrawerProvider>,
    );
    expect(onCloseMathScanner).toHaveBeenCalledTimes(1);
  });
});

/** A banner's layout pass: the height its onLayout reports. */
async function layOut(mock: jest.Mock, height: number) {
  const props = mock.mock.calls.at(-1)?.[0] as { onHeightChange: (height: number) => void };
  await act(async () => props.onHeightChange(height));
}

/** The screen's own layout hook feeding the body, as ChatScreen wires it. */
function LaidOutChat({ nudge, fontScale = 1, out = false, isPaid = false }: { nudge: boolean; fontScale?: number; out?: boolean; isPaid?: boolean }) {
  const metrics = useChatLayoutMetrics({
    insetsTop: 62, insetsBottom: 34, windowHeight: 956, fontScale, keyboardHeight: 0, composerHeight: 64,
    attachmentExtra: 0, messagesLength: 1, streaming: false, lastMessageId: "message-1",
  });
  const layout = useMemo(() => ({
    ...baseProps.layout,
    headerInset: metrics.headerInset,
    restingComposerClearance: metrics.restingComposerClearance,
    restingListBottomPad: metrics.restingListBottomPad,
    emptyHeight: metrics.emptyHeight,
    onBannerExtraChange: metrics.onBannerExtraChange,
  }), [metrics]);
  return <ChatScreenBody {...baseProps} layout={layout} chrome={{ ...baseProps.chrome, quotaNudgeVisible: nudge, quotaOut: out, isPaid, onQuotaUpgrade: isPaid ? undefined : baseProps.chrome.onQuotaUpgrade }} />;
}

// The quota nudge over the composer covered the newest reply's Copy, Listen, rating and
// Regenerate, and the home's last-chat card (iPhone 17 Pro Max Simulator, 2026-12-08).
describe("ChatScreenBody: the banner over the composer", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockReadAloudShowing = false;
  });

  it.each([false, true])("keeps the exhausted-day footer above read-aloud without a banner (paid %s)", async (isPaid) => {
    const view = await render(<LaidOutChat nudge={false} out isPaid={isPaid} />);
    const restingPad = mockChatMessageList.mock.calls.at(-1)?.[0].listBottomPad;
    mockReadAloudShowing = true;
    await view.rerender(<LaidOutChat nudge={false} out isPaid={isPaid} />);
    const list = mockChatMessageList.mock.calls.at(-1)?.[0];
    const playerBottom = mockReadAloudPlayer.mock.calls.at(-1)?.[0].bottomOffset;
    expect(list.listBottomPad).toBe(restingPad + 40 + CHAT_FLOAT_GAP);
    expect(list.listBottomPad).toBeGreaterThanOrEqual(playerBottom + 40);
    expect((await render(<>{list.footer}</>)).getByTestId("chat-quota-reply")).toBeOnTheScreen();
    mockReadAloudShowing = false;
    await view.rerender(<LaidOutChat nudge={false} out isPaid={isPaid} />);
    expect(mockChatMessageList.mock.calls.at(-1)?.[0].listBottomPad).toBe(restingPad);
  });

  it("reports the showing banner's height to the layout, and 0 once it hides", async () => {
    const onBannerExtraChange = jest.fn();
    const layout = { ...baseProps.layout, onBannerExtraChange };
    const nudge = { ...baseProps.chrome, quotaNudgeVisible: true };
    const view = await render(<ChatScreenBody {...baseProps} layout={layout} chrome={nudge} />);
    expect(onBannerExtraChange).toHaveBeenLastCalledWith(0);

    await layOut(mockQuotaNudge, 43.4);
    expect(onBannerExtraChange).toHaveBeenLastCalledWith(44 + CHAT_FLOAT_GAP);
    // The same height again, rounded, is no new report.
    const reports = onBannerExtraChange.mock.calls.length;
    await layOut(mockQuotaNudge, 43.8);
    expect(onBannerExtraChange).toHaveBeenCalledTimes(reports);

    await view.rerender(<ChatScreenBody {...baseProps} layout={layout} chrome={baseProps.chrome} />);
    expect(onBannerExtraChange).toHaveBeenLastCalledWith(0);

    // An error takes the same place, measured on its own.
    const error = { kind: "generic", message: "Something went wrong" } as never;
    await view.rerender(<ChatScreenBody {...baseProps} layout={layout} chrome={{ ...nudge, chatError: error }} />);
    await layOut(mockInlineError, 60);
    expect(onBannerExtraChange).toHaveBeenLastCalledWith(60 + CHAT_FLOAT_GAP);

    // The error goes: the nudge is back, and the error's height is not lent to it.
    await view.rerender(<ChatScreenBody {...baseProps} layout={layout} chrome={nudge} />);
    expect(onBannerExtraChange).toHaveBeenLastCalledWith(0);
  });

  it("lifts jump to latest above the banner, never onto it", async () => {
    const chrome = { ...baseProps.chrome, showScrollToBottom: true, quotaNudgeVisible: true };
    await render(<ChatScreenBody {...baseProps} chrome={chrome} />);
    expect(mockScrollFab).toHaveBeenLastCalledWith(expect.objectContaining({ bottomOffset: 104 }));

    await layOut(mockQuotaNudge, 44);
    const nudgeBottom = mockQuotaNudge.mock.calls.at(-1)?.[0].bottomOffset;
    expect(nudgeBottom).toBe(104);
    expect(mockScrollFab).toHaveBeenLastCalledWith(
      expect.objectContaining({ bottomOffset: nudgeBottom + 44 + CHAT_FLOAT_GAP }),
    );
  });

  it("keeps the newest row and the home's foot clear of the banner's top", async () => {
    const view = await render(<LaidOutChat nudge />);
    await layOut(mockQuotaNudge, 44);

    const bannerTop = mockQuotaNudge.mock.calls.at(-1)?.[0].bottomOffset + 44;
    const list = mockChatMessageList.mock.calls.at(-1)?.[0];
    expect(list.listBottomPad).toBeGreaterThanOrEqual(bannerTop);
    expect(list.headerInset + list.emptyHeight).toBeLessThanOrEqual(956 - bannerTop);

    await view.rerender(<LaidOutChat nudge={false} />);
    const resting = mockChatMessageList.mock.calls.at(-1)?.[0];
    expect(resting.listBottomPad).toBe(list.listBottomPad - 44 - CHAT_FLOAT_GAP);
    expect(resting.emptyHeight).toBe(list.emptyHeight + 44 + CHAT_FLOAT_GAP);
  });
});
