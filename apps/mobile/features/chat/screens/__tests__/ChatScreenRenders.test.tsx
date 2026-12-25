import type { ReactNode } from "react";
import { Keyboard, Platform, type KeyboardEvent } from "react-native";
import type { SharedValue } from "react-native-reanimated";
import { act, render } from "@testing-library/react-native";

import { fakeAndroidBack } from "@/components/__tests__/support/androidBack";
import { AttachmentSourceSheet } from "@/features/attachments/components/AttachmentSourceSheet";
import { AttachmentError } from "@/features/attachments/model/attachmentErrors";
import { KEYBOARD_CHECK_MS } from "@/features/chat/hooks/useKeyboardCorrection";
import HomeScreen from "@/features/chat/screens/ChatScreen";
import { closeDrawer, isDrawerOpenGlobal, openDrawer } from "@/features/chat/drawer/drawer";
import { useMathKeyboardInsert } from "@/features/chat/hooks/useMathKeyboardInsert";
import type { User } from "@/lib/api";
import type { FirstReplyContext } from "@/features/chat/model/firstReply";

/**
 * The chat screen while the keyboard and the drawer move: how often it
 * renders, and whether the thread follows the keyboard. Every hook the screen
 * calls is a stub except the keyboard inset, the scroll hook, the layout
 * metrics, the body props and the drawer shell, so a render here is the
 * screen reacting to the keyboard or the drawer and nothing else.
 */

type KeyboardFrame = { state: number; height: number };
type Reaction = { previous: unknown; run: () => void };

jest.mock("react-native-reanimated", () => {
  const React = jest.requireActual("react") as typeof import("react");
  const { View } = jest.requireActual("react-native") as typeof import("react-native");
  const keyboard = { state: { value: 0 }, height: { value: 0 } };
  const reactions = new Set<Reaction>();
  const id = <T,>(value: T) => value;
  return {
    __esModule: true,
    default: { View, createAnimatedComponent: id },
    createAnimatedComponent: id,
    runOnJS: id,
    runOnUI: id,
    withSpring: id,
    withTiming: id,
    useAnimatedKeyboard: () => keyboard,
    useAnimatedStyle: (factory: () => object) => factory(),
    useSharedValue: <T,>(value: T) =>
      React.useRef({
        value,
        set(next: T) {
          this.value = next;
        },
      }).current,
    useDerivedValue: <T,>(factory: () => T) => {
      const latest = React.useRef(factory);
      latest.current = factory;
      return React.useRef({
        get value() {
          return latest.current();
        },
      }).current;
    },
    // Runs like a mapper: on every keyboard frame, with the previous result.
    useAnimatedReaction: <T,>(prepare: () => T, react: (next: T, previous: T | null) => void) => {
      const latest = React.useRef({ prepare, react });
      latest.current = { prepare, react };
      React.useEffect(() => {
        const entry: Reaction = {
          previous: null,
          run: () => {
            const next = latest.current.prepare();
            latest.current.react(next, entry.previous as T | null);
            entry.previous = next;
          },
        };
        reactions.add(entry);
        return () => {
          reactions.delete(entry);
        };
      }, []);
    },
    mockEmitKeyboard(frame: KeyboardFrame) {
      keyboard.state.value = frame.state;
      keyboard.height.value = frame.height;
      reactions.forEach((reaction) => reaction.run());
    },
  };
});

const mockChatRenders = jest.fn();
const mockBodyProps = jest.fn();
const mockHeaderProps = jest.fn();
/** The chat is the screen on top, unless a test pushes another over it. */
const mockScreen = { onTop: true };
/** What the stubbed body draws: nothing, unless a test puts real views in it. */
const mockBody: { content: (() => ReactNode) | null } = { content: null };
const mockNoop = () => {};
const mockAsyncNoop = async () => {};
let mockMessages: { id: string }[] = [];

const mockChat = {
  editThread: mockNoop,
  streaming: false,
  finalizing: false,
  sendingMessageId: null,
  sendMessage: mockAsyncNoop,
  rejectedSend: null,
  retryRejectedSend: mockNoop,
  restoreRejectedAttachmentDraft: mockNoop,
  beginRegenerateUi: mockNoop,
  cancelRegenerateUi: mockNoop,
  regenerateResponse: mockAsyncNoop,
  stopGeneration: mockNoop,
  connect: mockNoop,
};
const mockRouteLoader = {
  newerPage: null as { loading: boolean; load: () => Promise<void> } | null,
  jumpToLatest: async (): Promise<"shown" | "failed" | "left"> => "shown",
  preferLatest: jest.fn(),
  setSeenRows: jest.fn(),
  chatLoading: false,
  hasMoreOlder: false,
  loadingOlder: false,
  loadOlderMessages: mockAsyncNoop,
  highlightedMessageId: null,
  startNewChat: mockNoop,
};
const mockTitle = { titleGenerating: false, awaitTitle: mockAsyncNoop, handleFirstReply: jest.fn() };
const mockChatActions = {
  showActionBanner: mockNoop,
  menuVisible: false,
  setMenuVisible: mockNoop,
  renameVisible: false,
  renameText: "",
  setRenameText: mockNoop,
  setRenameVisible: mockNoop,
  actionBanner: null,
  dismissActionBanner: mockNoop,
  handleFeedback: mockNoop,
  handleSaveEmailDraft: async () => true,
  confirmRename: mockAsyncNoop,
  loadTranscriptMessages: async () => [],
  onShareFromMenu: mockNoop,
  onExportPdfFromMenu: mockNoop,
  onRenameFromMenu: mockNoop,
  onTogglePinFromMenu: mockNoop,
  onToggleArchiveFromMenu: mockNoop,
  onDeleteFromMenu: mockNoop,
};
const mockSend = {
  setInput: mockNoop,
  pendingAttachment: null,
  removePendingAttachment: mockNoop,
  attachPicking: false,
  sendPhase: "idle",
  attachSheetOpen: false,
  setAttachSheetOpen: mockNoop,
  handleSend: mockAsyncNoop,
  sendTappedLine: mockAsyncNoop,
  restoreComposerDraft: mockNoop,
  handlePickAttachment: mockNoop,
  handleAttachmentSheetSelect: mockAsyncNoop,
  handleMathScanCaptured: mockNoop,
  mathScannerOpen: false,
  setMathScannerOpen: mockNoop,
};
const mockLiveTalk = {
  open: mockNoop,
  close: mockNoop,
  toggle: mockAsyncNoop,
  toggleMute: mockNoop,
  visible: false,
  muted: false,
  phase: "idle",
  voicePlaying: false,
};
const mockErrorHandlers = {
  chatError: null,
  handleChatError: mockNoop,
  handleStreamBusy: mockNoop,
  dismissChatError: mockNoop,
  handleRejectedSendChange: mockNoop,
};
const mockMarkRefusedDay = jest.fn();
const mockQuotaNudge = {
  show: false,
  usedPct: 0,
  outOfMessages: false,
  usageReady: true,
  dismiss: mockNoop,
  applyTurnUsage: mockNoop,
  markRefusedDay: mockMarkRefusedDay,
};
const mockImageGen = { generating: false, cancel: mockNoop, submitPrompt: mockAsyncNoop, retry: mockNoop };
const mockDictation = {
  voiceInputAvailable: false,
  voiceRecording: false,
  voiceTranscribing: false,
  voiceSending: false,
  voiceMeterLevel: { value: 0 } as SharedValue<number>,
  toggleVoiceInput: mockAsyncNoop,
  sendVoiceTake: mockAsyncNoop,
  cancelVoiceInput: mockNoop,
};
const mockDraft = { activeChatId: null, draftChatId: null, discardEmptyChat: jest.fn() };
const mockModels = { isPaid: false, autoEnabled: true, modelEnabledSet: new Set<string>(), AUTO_MODEL_ID: "auto" };
const mockComposerState = { selectedModel: "auto" };
const mockMessageList = { headerTitleLabel: null, renderItem: () => null };
const mockRegenerate = { regenerate: mockAsyncNoop, regenerating: false };
const mockAuth = { token: "token", user: null as User | null, updateUser: mockAsyncNoop, profileValidated: true };
const mockRouter = { push: mockNoop, replace: mockNoop, setParams: mockNoop };

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 1 }));
// The header reads the drawer list's row (useChatMetadata); no list is held here.
jest.mock("@/features/chat/model/chatListCache", () => ({
  getCachedChatList: () => undefined, getFetchedChat: () => undefined, subscribeChatList: () => () => {},
}));
// Online, the screens are as tall as the window (the safe-area mock's own frame is 640 pt).
jest.mock("@/features/chat/hooks/useScreenHeight", () => ({
  useScreenHeight: () => jest.requireActual<typeof import("react-native")>("react-native").Dimensions.get("window").height,
}));
// The location switch's module keeps when the account's place was saved, in a file.
jest.mock("@/lib/storage/syncRecords", () => ({ recentSyncAt: async () => null, recordSync: async () => {} }));
jest.mock("expo-router", () => ({
  Redirect: () => null,
  useLocalSearchParams: () => ({}),
  useNavigation: () => ({ isFocused: () => mockScreen.onTop }),
  useIsFocused: () => mockScreen.onTop,
  useRouter: () => mockRouter,
}));
jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => mockAuth, useAuthOptional: () => mockAuth }));
const mockTakePlansOffer = jest.fn(async (..._args: unknown[]) => "nudge");
jest.mock("@/features/billing/model/welcomePlans", () => ({ takePlansOffer: (...args: unknown[]) => mockTakePlansOffer(...args) }));
jest.mock("@/features/billing/model/purchases", () => ({
  isStoreReady: () => true,
  subscribeStoreReady: () => () => {},
}));
jest.mock("@/features/chat/drawer/ConversationList", () => ({ ConversationList: () => null }));
jest.mock("@/features/chat/components/ChatScreenBody", () => ({
  ChatScreenBody: (props: { list: { header: ReactNode } }) => {
    mockBodyProps(props);
    return <>{props.list.header}{mockBody.content?.()}</>;
  },
}));
/** The ⋮ menu's props, newest last. */
const mockMenuProps: { liveTalk: { onPress: () => void; disabled: boolean } }[] = [];
jest.mock("@/features/chat/components/ChatScreenMenuSheets", () => ({
  ChatScreenMenuSheets: (props: (typeof mockMenuProps)[number]) => {
    mockMenuProps.push(props);
    return null;
  },
}));
jest.mock("@/features/chat/components/ChatHeader", () => ({
  ChatHeader: (props: { titleGenerating: boolean }) => { mockHeaderProps(props); return null; },
}));
jest.mock("@/features/chat/components/ChatComposer", () => ({ COMPOSER_HEIGHT: 56 }));
jest.mock("@/features/attachments/components/ComposerAttachmentPreview", () => ({
  composerAttachmentExtra: () => 0,
}));
jest.mock("@/features/speech/components/LiveTalkOverlay", () => ({ LiveTalkOverlay: () => null }));
jest.mock("@/features/chat/hooks/useChat", () => ({
  useChat: (_token: unknown, _chatId: unknown, options: { onFirstReply: (reply: FirstReplyContext) => void }) => {
    mockChatOptions.push(options);
    mockChatRenders();
    return { ...mockChat, messages: mockMessages };
  },
}));
const mockChatOptions: { onFirstReply: (reply: FirstReplyContext) => void }[] = [];
jest.mock("@/features/chat/hooks/useChatTitle", () => ({ useChatTitle: () => mockTitle }));
jest.mock("@/features/chat/hooks/useChatActions", () => ({ useChatActions: () => mockChatActions }));
jest.mock("@/features/chat/hooks/useChatComposerState", () => ({ useChatComposerState: () => mockComposerState }));
jest.mock("@/features/chat/hooks/useComposerDictation", () => ({ useComposerDictation: () => mockDictation }));
jest.mock("@/features/chat/hooks/useChatMessageList", () => ({ useChatMessageList: () => mockMessageList }));
jest.mock("@/features/chat/hooks/useChatRegenerate", () => ({ useChatRegenerate: () => mockRegenerate }));
const mockRouteLoaderOptions: { title?: typeof mockTitle; showActionBanner?: unknown; imageGenerating?: boolean; stopGeneration?: () => void }[] = [];
jest.mock("@/features/chat/hooks/useChatRouteLoader", () => ({
  useChatRouteLoader: (options: (typeof mockRouteLoaderOptions)[number]) => {
    mockRouteLoaderOptions.push(options);
    return mockRouteLoader;
  },
}));
type MockSendOptions = { beforeSend?: () => Promise<void>; reportUploadFailure?: (error: unknown) => void };
const mockSendOptions: MockSendOptions[] = [];
jest.mock("@/features/chat/hooks/useChatSend", () => ({
  useChatSend: (options: MockSendOptions) => {
    mockSendOptions.push(options);
    return mockSend;
  },
}));
const mockLiveTalkOptions: { onFirstReply: (id?: string | null, userText?: string) => void; ensureChatId: (isCurrent: () => boolean) => Promise<string | null | undefined> }[] = [];
jest.mock("@/features/speech/hooks/useLiveTalk", () => ({
  useLiveTalk: (options: (typeof mockLiveTalkOptions)[number]) => {
    mockLiveTalkOptions.push(options);
    return mockLiveTalk;
  },
}));
jest.mock("@/features/chat/hooks/useEnsureChatId", () => ({ useEnsureChatId: () => mockEnsureChatId }));
const mockEnsureChatId = async (view?: { isCurrent: () => boolean; discard: (id: string) => unknown }) => {
  if (!view || view.isCurrent()) return "chat-1";
  view.discard("chat-new");
  return null;
};
jest.mock("@/features/chat/hooks/useDraftChat", () => ({ useDraftChat: () => mockDraft }));
jest.mock("@/hooks/useModels", () => ({ useModels: () => mockModels }));
const mockNetwork = { isOffline: false, status: "offline", recheck: async () => false };
jest.mock("@/contexts/NetworkContext", () => ({ useNetwork: () => mockNetwork }));
const mockErrorHandlersCalls = jest.fn((..._args: unknown[]) => mockErrorHandlers);
/** The card's Try again: a no-op unless a test runs the real one. */
const mockErrorRecovery = jest.fn((..._args: unknown[]) => mockNoop);
jest.mock("@/features/chat/hooks/useChatErrorHandlers", () => ({
  useChatErrorHandlers: (...args: unknown[]) => mockErrorHandlersCalls(...args),
  useChatErrorRecovery: (...args: unknown[]) => mockErrorRecovery(...args),
  useChatStreamLifecycle: () => undefined,
}));
jest.mock("@/features/chat/hooks/useQuotaNudge", () => ({ useQuotaNudge: () => mockQuotaNudge }));
jest.mock("@/features/todos/context/TodosContext", () => ({ useTodosOptional: () => null }));
const mockImageGenOptions: {
  onOpenUpgrade?: () => void;
  onOfflineBlocked?: () => void;
  onDayRefused?: () => void;
}[] = [];
jest.mock("@/features/chat/hooks/useChatImageGeneration", () => ({
  useChatImageGeneration: (options: (typeof mockImageGenOptions)[number]) => {
    mockImageGenOptions.push(options);
    return mockImageGen;
  },
}));

const { mockEmitKeyboard } = jest.requireMock("react-native-reanimated") as {
  mockEmitKeyboard: (frame: KeyboardFrame) => void;
};

const OPENING = 1;
const OPEN = 2;
const CLOSING = 3;
const CLOSED = 4;
const KEYBOARD_HEIGHT = 336;
const FRAMES = 30;

/** Reanimated's iOS estimate of the keyboard curve (REAKeyboardEventObserver), one value per frame. */
function curve(a2: number, b1: number, b2: number, c1: number, c2: number): number[] {
  return Array.from({ length: FRAMES }, (_, frame) => {
    const x = (frame + 1) / FRAMES;
    return 1 - (1 - x) ** a2 - b1 * x * (1 - x) ** b2 - c1 * x ** 2 * (1 - x) ** c2;
  });
}

const openingFrames: KeyboardFrame[] = curve(4.62, 2.44, 9.82, 0.22, 2.09).map((progress) => ({
  state: OPENING,
  height: Math.round(KEYBOARD_HEIGHT * progress),
}));
const closingFrames: KeyboardFrame[] = curve(5.65, 2.74, 8.38, 0.93, 3.29).map((progress) => ({
  state: CLOSING,
  height: Math.round(KEYBOARD_HEIGHT * (1 - progress)),
}));

/** Keyboard frames reach JS 16 ms apart (60 fps); timers are fake, so the scroll hook's waits run on this clock. */
const FRAME_MS = 16;

/** Each step runs in its own act, the way each keyboard frame reaches JS in its own task, then a frame passes. */
async function rendersDuring(steps: (() => void)[]): Promise<number> {
  const before = mockChatRenders.mock.calls.length;
  for (const step of steps) {
    await act(async () => {
      step();
    });
    await act(async () => {
      jest.advanceTimersByTime(FRAME_MS);
    });
  }
  return mockChatRenders.mock.calls.length - before;
}

async function wait(ms: number): Promise<number> {
  const before = mockChatRenders.mock.calls.length;
  await act(async () => {
    jest.advanceTimersByTime(ms);
  });
  return mockChatRenders.mock.calls.length - before;
}

const emitAll = (frames: KeyboardFrame[]) => frames.map((frame) => () => mockEmitKeyboard(frame));
const frames = (state: number, heights: number[]) => heights.map((height) => ({ state, height }));

type BodyProps = {
  layout: {
    keyboardLift: { value: number };
    restingListBottomPad: number;
    restingComposerClearance: number;
    emptyHeight: number;
  };
  list: { listRef: { current: unknown }; onScroll: (event: unknown) => void };
};
const lastBody = () => mockBodyProps.mock.calls.at(-1)?.[0] as BodyProps;
// Tests have no safe area, so the composer rests on the 10 pt minimum pad.
const IDLE_BOTTOM_PAD = 10;
/** The empty state is the one layout value that waits for the keyboard to settle. */
const emptyHeightWith = (resting: number, keyboard: number) =>
  resting - Math.max(0, keyboard - IDLE_BOTTOM_PAD);

/**
 * A thread taller than the screen (2000 pt to scroll), at `offset`, 2000 being
 * its end. Records when it is pinned to the end again.
 */
function attachList(offset = 2000) {
  let start = Date.now();
  const pinnedAt: number[] = [];
  lastBody().list.listRef.current = {
    scrollToEnd: () => pinnedAt.push(Date.now() - start),
    getAbsoluteLastScrollOffset: () => offset,
    getChildContainerDimensions: () => ({ width: 390, height: 2700 }),
    getWindowSize: () => ({ width: 390, height: 700 }),
  };
  return {
    pinnedAt,
    restartClock: () => {
      start = Date.now();
      pinnedAt.length = 0;
    },
  };
}

beforeEach(() => {
  jest.useFakeTimers();
  mockMessages = [];
  mockChat.streaming = false;
  mockNetwork.isOffline = false;
  mockLiveTalk.visible = false;
  mockDictation.voiceRecording = false;
  mockSend.attachPicking = false;
  mockSend.sendPhase = "idle";
  mockDictation.voiceTranscribing = false;
  mockMenuProps.length = 0;
  mockAuth.user = null;
  mockQuotaNudge.outOfMessages = false;
  mockQuotaNudge.usageReady = true;
  mockTakePlansOffer.mockClear();
  mockRouteLoader.preferLatest.mockClear();
  mockTitle.titleGenerating = false;
  mockScreen.onTop = true;
  mockBody.content = null;
  // Nothing is mounted yet, so this only puts the shared keyboard back down.
  mockEmitKeyboard({ state: CLOSED, height: 0 });
});

afterEach(() => {
  jest.useRealTimers();
});

// Review of #2621: the screen hands its token and open chat to the error handlers, which read
// the chat again when a send is refused as not found.
it("hands its token and open chat to the error handlers", async () => {
  await render(<HomeScreen />);
  expect(mockErrorHandlersCalls).toHaveBeenLastCalledWith(expect.any(Boolean), { token: "token", chatId: null });
});

describe("ChatScreen renders", () => {
  it("renders once per keyboard show and once per hide, with the settled height", async () => {
    await render(<HomeScreen />);
    const resting = lastBody().layout.emptyHeight;

    const show = await rendersDuring(
      emitAll([...openingFrames, { state: OPEN, height: KEYBOARD_HEIGHT }]),
    );
    expect(lastBody().layout.emptyHeight).toBe(emptyHeightWith(resting, KEYBOARD_HEIGHT));

    const hide = await rendersDuring(emitAll([...closingFrames, { state: CLOSED, height: 0 }]));
    expect(lastBody().layout.emptyHeight).toBe(resting);

    expect({ show, hide }).toEqual({ show: 1, hide: 1 });
  });

  it("moves the list space and the chrome with each keyboard frame while React holds the resting layout", async () => {
    await render(<HomeScreen />);
    const resting = lastBody().layout;

    const midway = openingFrames[FRAMES / 2];
    await rendersDuring(emitAll(openingFrames.slice(0, FRAMES / 2 + 1)));
    expect(lastBody().layout).toBe(resting);
    expect(resting.keyboardLift.value).toBe(midway.height - IDLE_BOTTOM_PAD);

    await rendersDuring(emitAll([...openingFrames.slice(FRAMES / 2 + 1), { state: OPEN, height: KEYBOARD_HEIGHT }]));
    const open = lastBody().layout;
    expect(open.keyboardLift.value).toBe(KEYBOARD_HEIGHT - IDLE_BOTTOM_PAD);
    expect(open.restingListBottomPad).toBe(resting.restingListBottomPad);
    expect(open.restingComposerClearance).toBe(resting.restingComposerClearance);
    expect(open.emptyHeight).toBe(emptyHeightWith(resting.emptyHeight, KEYBOARD_HEIGHT));
  });

  it("does not render when the drawer opens or closes", async () => {
    await render(<HomeScreen />);

    const open = await rendersDuring([() => openDrawer()]);
    const close = await rendersDuring([() => closeDrawer()]);

    expect({ open, close }).toEqual({ open: 0, close: 0 });
  });
});

describe("ChatScreen sends", () => {
  it("bring the newest message into view, even scrolled up with no newer page to load", async () => {
    // Live: a send while scrolled up left the bubble and the reply below the screen.
    mockMessages = [{ id: "m1" }, { id: "m2" }];
    await render(<HomeScreen />);
    const list = attachList(400);
    const beforeSend = mockSendOptions.at(-1)?.beforeSend;
    expect(beforeSend).toEqual(expect.any(Function));
    await act(async () => {
      await beforeSend?.();
    });
    // Both: the deferred older window let go, and the list scrolled to its end (review of #3166).
    expect(mockRouteLoader.preferLatest).toHaveBeenCalled();
    expect(list.pinnedAt.length).toBeGreaterThan(0);
  });

  // Review of #3166: the scroll-to-latest button lets the deferred older window go too, and the
  // list tells the paging which rows the reader sees, so a path back that skips it still counts.
  it("scroll-to-latest lets the older window go and scrolls; paging hears what the reader sees", async () => {
    mockMessages = [{ id: "m1" }, { id: "m2" }];
    const view = await render(<HomeScreen />);
    const list = attachList(400);
    const chrome = (lastBody() as unknown as { chrome: { onScrollToLatest: () => void } }).chrome;
    // A streamed frame renders the screen again: the button keeps its function, so the chrome's
    // memo holds (review of #3166).
    mockChat.streaming = true;
    await view.rerender(<HomeScreen />);
    expect((lastBody() as unknown as { chrome: { onScrollToLatest: () => void } }).chrome.onScrollToLatest)
      .toBe(chrome.onScrollToLatest);
    await act(async () => { chrome.onScrollToLatest(); });
    expect(mockRouteLoader.preferLatest).toHaveBeenCalledTimes(1);
    expect(list.pinnedAt.length).toBeGreaterThan(0);
    expect((lastBody() as unknown as { list: { onRowsSeen: unknown } }).list.onRowsSeen).toBe(mockRouteLoader.setSeenRows);
  });
});

describe("ChatScreen when the keyboard changes size, turns back or never reports that it settled", () => {
  it("takes a new height while open (emoji keyboard, QuickType bar) with one render", async () => {
    await render(<HomeScreen />);
    const resting = lastBody().layout.emptyHeight;
    await rendersDuring(emitAll([...openingFrames, { state: OPEN, height: KEYBOARD_HEIGHT }]));

    const taller = KEYBOARD_HEIGHT + 44;
    const grow = await rendersDuring(
      emitAll([...frames(OPENING, [350, 366, taller]), { state: OPEN, height: taller }]),
    );
    expect(grow).toBe(1);
    expect(lastBody().layout.emptyHeight).toBe(emptyHeightWith(resting, taller));
  });

  it("does not render for a drag-to-dismiss the user lets go of", async () => {
    await render(<HomeScreen />);
    const resting = lastBody().layout.emptyHeight;
    await rendersDuring(emitAll([...openingFrames, { state: OPEN, height: KEYBOARD_HEIGHT }]));

    const dragged = await rendersDuring(
      emitAll([
        ...frames(CLOSING, [320, 290, 250, 230]),
        ...frames(OPENING, [260, 300, KEYBOARD_HEIGHT]),
        { state: OPEN, height: KEYBOARD_HEIGHT },
      ]),
    );
    expect(dragged).toBe(0);
    expect(lastBody().layout.emptyHeight).toBe(emptyHeightWith(resting, KEYBOARD_HEIGHT));
  });

  it("settles on a keyboard that stops moving even when OPEN or CLOSED never comes", async () => {
    await render(<HomeScreen />);
    const resting = lastBody().layout.emptyHeight;

    // Android's transition count can stick, leaving the state OPENING or CLOSING for good.
    expect(await rendersDuring(emitAll(openingFrames))).toBe(0);
    expect(await wait(100 - FRAME_MS)).toBe(1);
    expect(lastBody().layout.emptyHeight).toBe(emptyHeightWith(resting, KEYBOARD_HEIGHT));

    expect(await rendersDuring(emitAll(closingFrames))).toBe(0);
    expect(await wait(100 - FRAME_MS)).toBe(1);
    expect(lastBody().layout.emptyHeight).toBe(resting);
  });
});

describe("ChatScreen thread while the keyboard moves", () => {
  it("catches up with the keyboard while it opens and while it closes, not only once it stops", async () => {
    // A thread: an empty chat (the home) is never pinned (useChatScroll).
    mockMessages = [{ id: "m1" }, { id: "m2" }];
    await render(<HomeScreen />);
    const list = attachList();

    // The keyboard is up by frame 26 (416 ms) and reports OPEN at frame 30 (480 ms).
    await rendersDuring(emitAll([...openingFrames, { state: OPEN, height: KEYBOARD_HEIGHT }]));
    await wait(500);
    expect(list.pinnedAt.filter((ms) => ms < 416).length).toBeGreaterThanOrEqual(2);
    // The same moments as when every ~48 pt step rendered the screen (measured on main):
    // the 50 ms wait each step restarts runs out where the keyboard slows between steps.
    expect(list.pinnedAt).toEqual([194, 306, 482]);

    // Down by frame 25 (400 ms).
    list.restartClock();
    await rendersDuring(emitAll([...closingFrames, { state: CLOSED, height: 0 }]));
    await wait(500);
    expect(list.pinnedAt).toEqual([178, 274, 434]);
  });

  it("leaves a thread the reader has scrolled up where it is", async () => {
    mockMessages = [{ id: "m1" }, { id: "m2" }];
    await render(<HomeScreen />);
    const { pinnedAt } = attachList(0);
    await act(async () => {
      lastBody().list.onScroll({
        nativeEvent: {
          contentOffset: { x: 0, y: 0 },
          contentSize: { width: 390, height: 2700 },
          layoutMeasurement: { width: 390, height: 700 },
        },
      });
    });

    await rendersDuring(emitAll([...openingFrames, { state: OPEN, height: KEYBOARD_HEIGHT }]));
    await wait(500);
    expect(pinnedAt).toEqual([]);
  });
});

describe("ChatScreen on Android when the keyboard closes without Reanimated following it", () => {
  const listeners = new Map<string, Set<(event: KeyboardEvent) => void>>();
  const keyboardEvent = (name: string, height = 0) =>
    act(async () => {
      const event = { endCoordinates: { height, screenX: 0, screenY: 0, width: 0 } } as KeyboardEvent;
      for (const listener of listeners.get(name) ?? []) listener(event);
    });

  beforeEach(() => {
    jest.replaceProperty(Platform, "OS", "android");
    listeners.clear();
    jest.spyOn(Keyboard, "addListener").mockImplementation(((name: string, listener: (event: KeyboardEvent) => void) => {
      const set = listeners.get(name) ?? new Set();
      set.add(listener);
      listeners.set(name, set);
      return { remove: () => set.delete(listener) };
    }) as never);
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it("puts the composer back down on the keyboard that is really there", async () => {
    await render(<HomeScreen />);
    const resting = lastBody().layout.emptyHeight;
    await keyboardEvent("keyboardDidShow", KEYBOARD_HEIGHT);
    await rendersDuring(emitAll([...openingFrames, { state: OPEN, height: KEYBOARD_HEIGHT }]));
    expect(lastBody().layout.keyboardLift.value).toBe(KEYBOARD_HEIGHT - IDLE_BOTTOM_PAD);

    // Back, a sheet or another app closes it; Reanimated, still OPEN, ignores the zero inset.
    await keyboardEvent("keyboardDidHide");
    expect(lastBody().layout.keyboardLift.value).toBe(KEYBOARD_HEIGHT - IDLE_BOTTOM_PAD);
    expect(await wait(KEYBOARD_CHECK_MS)).toBe(1);

    expect(lastBody().layout.keyboardLift.value).toBe(0);
    expect(lastBody().layout.emptyHeight).toBe(resting);
  });

  it("lays the thread out at rest again after a keyboard Reanimated never saw closes (a sheet's field)", async () => {
    await render(<HomeScreen />);
    const resting = lastBody().layout.emptyHeight;
    await keyboardEvent("keyboardDidShow", KEYBOARD_HEIGHT);
    await wait(KEYBOARD_CHECK_MS);
    expect(lastBody().layout.emptyHeight).toBe(emptyHeightWith(resting, KEYBOARD_HEIGHT));

    await keyboardEvent("keyboardDidHide");
    await wait(KEYBOARD_CHECK_MS);
    expect(lastBody().layout.keyboardLift.value).toBe(0);
    expect(lastBody().layout.emptyHeight).toBe(resting);
  });

  it("leaves a hide Reanimated follows to Reanimated", async () => {
    await render(<HomeScreen />);
    const resting = lastBody().layout.emptyHeight;
    await keyboardEvent("keyboardDidShow", KEYBOARD_HEIGHT);
    await rendersDuring(emitAll([...openingFrames, { state: OPEN, height: KEYBOARD_HEIGHT }]));
    await keyboardEvent("keyboardDidHide");

    const hide = await rendersDuring(emitAll([...closingFrames, { state: CLOSED, height: 0 }]));
    expect(hide + (await wait(KEYBOARD_CHECK_MS))).toBe(1);
    expect(lastBody().layout.keyboardLift.value).toBe(0);
    expect(lastBody().layout.emptyHeight).toBe(resting);
  });
});

describe("ChatScreen under a screen pushed over it", () => {
  it("leaves Android Back to that screen: the + sheet, the math pad and the drawer stay as they are", async () => {
    const back = fakeAndroidBack();
    const closeSheet = jest.fn();
    const pad: { current: ReturnType<typeof useMathKeyboardInsert> | null } = { current: null };
    function Body() {
      const math = useMathKeyboardInsert({ input: "", setInput: mockNoop });
      pad.current = math;
      return <AttachmentSourceSheet visible onClose={closeSheet} onSelect={mockNoop} />;
    }
    mockBody.content = () => <Body />;
    await render(<HomeScreen />);
    await act(async () => pad.current?.openMathBar());
    await act(async () => openDrawer());

    // Settings, To-do or Memory is on top: Back is theirs, and nothing in the chat moves.
    mockScreen.onTop = false;
    expect(back.press()).toBe(false);
    expect(isDrawerOpenGlobal()).toBe(true);
    expect(pad.current?.mathBarOpen).toBe(true);
    expect(closeSheet).not.toHaveBeenCalled();

    // Back on the chat, Back closes the last one opened first.
    mockScreen.onTop = true;
    await act(async () => {
      back.press();
    });
    expect(isDrawerOpenGlobal()).toBe(false);
    await act(async () => {
      back.press();
    });
    expect(pad.current?.mathBarOpen).toBe(false);
    expect(closeSheet).not.toHaveBeenCalled();
    back.press();
    expect(closeSheet).toHaveBeenCalledTimes(1);
    jest.restoreAllMocks();
  });
});

describe("ChatScreen wiring, with nothing bound after the render", () => {
  type WiredBody = {
    composer: { onStop: () => void };
    chrome: { onQuotaUpgrade: () => void; quotaOut: boolean };
    sheets: { upgradeVisible: boolean; upgradeSource?: string };
  };
  const wiredBody = () => mockBodyProps.mock.calls.at(-1)?.[0] as WiredBody;

  it("explains the tenth-message limit without an automatic sheet, and upgrades only when tapped", async () => {
    mockAuth.user = { id: "free-user", plan: "free" } as User;
    mockChat.streaming = true;
    const view = await render(<HomeScreen />);
    mockQuotaNudge.outOfMessages = true;
    mockChat.streaming = false;
    await view.rerender(<HomeScreen />);
    expect(mockTakePlansOffer).not.toHaveBeenCalled();
    expect(wiredBody().chrome.quotaOut).toBe(true);
    expect(wiredBody().sheets.upgradeVisible).toBe(false);
    await act(async () => wiredBody().chrome.onQuotaUpgrade());
    expect(wiredBody().sheets).toMatchObject({ upgradeVisible: true, upgradeSource: "quota" });
  });

  it("waits for initial usage before offering plans on an exhausted day's app open", async () => {
    mockAuth.user = { id: "free-user", plan: "free" } as User;
    mockQuotaNudge.usageReady = false;
    const view = await render(<HomeScreen />);
    expect(mockTakePlansOffer).not.toHaveBeenCalled();
    expect(wiredBody().sheets.upgradeVisible).toBe(false);
    mockQuotaNudge.usageReady = true;
    mockQuotaNudge.outOfMessages = true;
    await view.rerender(<HomeScreen />);
    expect(mockTakePlansOffer).not.toHaveBeenCalled();
    expect(wiredBody().chrome.quotaOut).toBe(true);
    expect(wiredBody().sheets.upgradeVisible).toBe(false);
  });

  it("gives replies, navigation and live talk the independent title lifecycle", async () => {
    await render(<HomeScreen />);
    expect(mockChatOptions.at(-1)?.onFirstReply).toBe(mockTitle.handleFirstReply);
    expect(mockRouteLoaderOptions.at(-1)?.title).toBe(mockTitle);
    // A call's chat no longer on screen is named by its own line, never this thread's (review
    // of #3193); the chat on screen by its thread.
    await act(async () => mockLiveTalkOptions.at(-1)?.onFirstReply("voice-chat", "Why is the sky blue?"));
    expect(mockTitle.handleFirstReply).toHaveBeenLastCalledWith({
      chatId: "voice-chat", firstUserText: "Why is the sky blue?", titleOnStream: false,
    });
    await act(async () => mockLiveTalkOptions.at(-1)?.onFirstReply(null, "Why is the sky blue?"));
    expect(mockTitle.handleFirstReply).toHaveBeenLastCalledWith({
      chatId: null, firstUserText: undefined, titleOnStream: false,
    });
  });

  it("shows and clears independent title progress in the header", async () => {
    const view = await render(<HomeScreen />);
    expect(mockHeaderProps.mock.calls.at(-1)?.[0].titleGenerating).toBe(false);
    mockTitle.titleGenerating = true;
    await view.rerender(<HomeScreen />);
    expect(mockHeaderProps.mock.calls.at(-1)?.[0].titleGenerating).toBe(true);
    mockTitle.titleGenerating = false;
    await view.rerender(<HomeScreen />);
    expect(mockHeaderProps.mock.calls.at(-1)?.[0].titleGenerating).toBe(false);
  });

  it("hands the route loader the banner and the picture's state as they are", async () => {
    await render(<HomeScreen />);
    const options = mockRouteLoaderOptions.at(-1);
    expect(options?.showActionBanner).toBe(mockChatActions.showActionBanner);
    expect(options?.imageGenerating).toBe(false);
  });

  it("stops the picture, the reply and its error with one Stop, from the composer and from the loader", async () => {
    const cancel = jest.spyOn(mockImageGen, "cancel");
    const stop = jest.spyOn(mockChat, "stopGeneration");
    const dismiss = jest.spyOn(mockErrorHandlers, "dismissChatError");
    try {
      await render(<HomeScreen />);
      await act(async () => wiredBody().composer.onStop());
      expect([cancel, stop, dismiss].map((spy) => spy.mock.calls.length)).toEqual([1, 1, 1]);
      // The loader's Stop (a deleted chat) is the same one, and stays the same across renders.
      expect(mockRouteLoaderOptions.at(-1)?.stopGeneration).toBe(wiredBody().composer.onStop);
    } finally {
      jest.restoreAllMocks();
    }
  });

  it("sends an upload refused for the day's messages to the chat's quota banner", async () => {
    // Review of #2845: without this wiring the refusal fell back to a toast with Send still on.
    const handleChatError = jest.spyOn(mockErrorHandlers, "handleChatError");
    try {
      await render(<HomeScreen />);
      await act(async () => mockSendOptions.at(-1)?.reportUploadFailure?.(new AttachmentError("messages_used")));
      expect(handleChatError).toHaveBeenCalledWith("", "quota_exceeded");
    } finally {
      jest.restoreAllMocks();
    }
  });

  // Review of #3161: on a window paged back from the latest reply, the error card's Try again
  // brings the latest page back first (the hook's choice, useChatErrorHandlers.test), and the
  // tap after it regenerates. The screen hands it the jump only while a newer page exists.
  it("hands the error card's Try again the jump to the latest page while one is paged back", async () => {
    const jump = jest.spyOn(mockRouteLoader, "jumpToLatest");
    const recovery = () => mockErrorRecovery.mock.lastCall?.[0] as { toLatest: (() => void) | null };
    try {
      await render(<HomeScreen />);
      expect(recovery().toLatest).toBeNull();

      mockRouteLoader.newerPage = { loading: false, load: mockAsyncNoop };
      await render(<HomeScreen />);
      await act(async () => recovery().toLatest?.());
      expect(jump).toHaveBeenCalledTimes(1);
    } finally {
      mockRouteLoader.newerPage = null;
      jest.restoreAllMocks();
    }
  });

  // #3204: a call's turns went under the old message it was opened from.
  it("starts live talk on the newest page, asked for after the call's checks, or not at all", async () => {
    const jump = jest.spyOn(mockRouteLoader, "jumpToLatest");
    try {
      const view = await render(<HomeScreen />);
      // The call holds the function it was opened with while the thread moves to an older window.
      const { ensureChatId } = mockLiveTalkOptions.at(-1)!;
      const start = () => ensureChatId(() => true);
      await expect(start()).resolves.toBe("chat-1");
      expect(jump).not.toHaveBeenCalled();
      mockRouteLoader.newerPage = { loading: false, load: mockAsyncNoop };
      await view.rerender(<HomeScreen />);
      await expect(start()).resolves.toBe("chat-1");
      expect(jump).toHaveBeenCalledTimes(1);
      jump.mockResolvedValueOnce("failed"); // said by the page's read: the call says nothing more
      await expect(start()).resolves.toBeUndefined();
    } finally {
      mockRouteLoader.newerPage = null;
      jest.restoreAllMocks();
    }
  });

  it("marks the day refused when a picture is refused at the spend cap", async () => {
    // Review of #2843: without this wiring a picture refused at user_spend_cap left Send on.
    await render(<HomeScreen />);
    expect(mockImageGenOptions.at(-1)?.onDayRefused).toBe(mockMarkRefusedDay);
  });

  it("opens the plans from a picture the plan cannot make", async () => {
    await render(<HomeScreen />);
    expect(wiredBody().sheets.upgradeVisible).toBe(false);
    await act(async () => mockImageGenOptions.at(-1)?.onOpenUpgrade?.());
    expect(wiredBody().sheets).toMatchObject({ upgradeVisible: true, upgradeSource: "other" });
  });
});

describe("ChatScreen's ⋮ Live talk", () => {
  const menuLiveTalk = () => mockMenuProps[mockMenuProps.length - 1]?.liveTalk;

  it("opens a call from an idle chat", async () => {
    await render(<HomeScreen />);
    expect(menuLiveTalk()).toEqual({ onPress: mockLiveTalk.open, disabled: false });
  });

  it("discards the chat made for a call hung up meanwhile", async () => {
    await render(<HomeScreen />);
    const { ensureChatId } = mockLiveTalkOptions[mockLiveTalkOptions.length - 1];
    expect(await ensureChatId(() => false)).toBeNull();
    expect(mockDraft.discardEmptyChat).toHaveBeenCalledWith("chat-new");
  });

  it("routes an offline tap to the offline card, never a call", async () => {
    mockNetwork.isOffline = true;
    const open = jest.spyOn(mockLiveTalk, "open");
    await render(<HomeScreen />);
    const chrome = () => (lastBody() as unknown as { chrome: { offlineFoot: unknown } }).chrome;
    expect(chrome().offlineFoot).toBeNull();
    expect(menuLiveTalk()?.disabled).toBe(false);
    await act(async () => { menuLiveTalk()?.onPress(); });
    expect(open).not.toHaveBeenCalled();
    // The thread's offline card shows.
    expect(chrome().offlineFoot).not.toBeNull();
    open.mockRestore();
  });

  it.each([
    ["a reply streams", () => { mockChat.streaming = true; }],
    ["a call is up", () => { mockLiveTalk.visible = true; }],
    ["a mic take records", () => { mockDictation.voiceRecording = true; }],
    ["a file is being picked", () => { mockSend.attachPicking = true; }],
    ["a send is under way", () => { mockSend.sendPhase = "uploading"; }],
    ["a take is written out", () => { mockDictation.voiceTranscribing = true; }],
  ])("waits, greyed, while %s", async (_case, arrange) => {
    arrange();
    await render(<HomeScreen />);
    expect(mockMenuProps.length).toBeGreaterThan(0);
    expect(menuLiveTalk()?.disabled).toBe(true);
  });
});
