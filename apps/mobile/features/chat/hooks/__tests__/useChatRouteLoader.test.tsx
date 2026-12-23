import { reportDisconnected, reportReconnected } from "@/lib/network/reconnectRefresh";
import { resetOutagesForTest } from "@/lib/network/outage";
import React, { memo, useLayoutEffect, useState } from "react";
import { useChatViewVersion } from "@/features/chat/hooks/useChatViewVersion";
import { AppState, Text } from "react-native";
import { act, render, waitFor } from "@testing-library/react-native";

import { useChatMetadata, type ChatMetadata } from "@/features/chat/hooks/useChatMetadata";
import { useChatRouteLoader } from "@/features/chat/hooks/useChatRouteLoader";
import { api, type Message } from "@/lib/api";
import * as foregroundRefresh from "@/lib/foregroundRefresh";
import { getCachedChat } from "@/features/chat/model/chatListCache";
import { onAppEvent } from "@/lib/appEvents";
import { subscribeChatGone } from "@/features/chat/model/chatGone";
import { abandonActiveChatIfDeleted } from "@/features/chat/drawer/drawer";
import {
  clearAllCachedChatMessages,
  clearCachedChatMessages,
  isCachedChatPageFresh,
  keepCachedChatPage,
  peekCachedChatPage,
  readCachedChatMessages,
} from "@/features/chat/model/messageCache";
import { OPENED_PAGE_WAIT_MS, whenOpenedPageSettled, withdrawFromOpenedPage } from "@/features/chat/model/openedPage";
import {
  resetComposerAttachmentQueueForTest,
  takeQueuedComposerAttachment,
} from "@/features/attachments/model/pendingComposerAttachment";
import type { PendingAttachment } from "@/features/attachments/model/attachments";
import type { PendingSend } from "@/features/chat/model/sendLogic";
import { ApiRequestError } from "@/lib/api/client";


let mockSession = 0;
let mockRevision = 0;
let mockChatChange: ((id: string, patch: Record<string, unknown> | null) => void) | undefined;
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => mockSession }));
jest.mock("@/features/chat/drawer/drawer", () => ({
  drawerClosed: jest.requireActual("@/lib/listenerSet").createListenerSet(),
  isDrawerOpenGlobal: () => false,
  getChatMutationRevision: () => mockRevision,
  subscribeChatChanges: (fn: typeof mockChatChange) => { mockChatChange = fn; return () => { mockChatChange = undefined; }; },
  removeChatGlobal: jest.fn(),
  abandonActiveChatIfDeleted: jest.fn(),
}));
jest.mock("@/lib/api/client", () => ({
  ApiRequestError: jest.requireActual("@/lib/api/errorBody").ApiRequestError,
}));

jest.mock("expo-router", () => ({
  useFocusEffect: (effect: () => void) => jest.requireActual("react").useEffect(effect, [effect]),
  useRouter: () => ({}),
}));
jest.mock("@/lib/api", () => ({
  api: {
    getChat: jest.fn(),
    listMessages: jest.fn(),
  },
}));
jest.mock("@/features/chat/model/chatListCache", () => {
  const getCachedChat = jest.fn((_id: string): unknown => undefined);
  // The header reads the list's row (useChatMetadata); the list itself never changes here.
  return {
    getCachedChat, getFetchedChat: (id: string) => getCachedChat(id),
    getCachedChatList: () => undefined, subscribeChatList: () => () => {},
  };
});
// The kept pages are real; the file behind them is not.
jest.mock("expo-file-system/legacy", () => ({ cacheDirectory: null }));
jest.mock("@/features/chat/model/messageCache", () => {
  const actual = jest.requireActual("@/features/chat/model/messageCache");
  return {
    ...actual,
    clearCachedChatMessages: jest.fn(actual.clearCachedChatMessages),
    keepCachedChatPage: jest.fn(actual.keepCachedChatPage),
    readCachedChatMessages: jest.fn(async () => null),
  };
});

/** The window-around read the highlight hook is handed: a test opens a Library window with it. */
let mockOpenAround: (messageId: string) => Promise<boolean> = async () => false;
jest.mock("@/features/chat/hooks/useChatHighlightScroll", () => ({
  useChatHighlightScroll: ({ openAround }: { openAround: (messageId: string) => Promise<boolean> }) => {
    mockOpenAround = openAround;
    return { highlightedMessageId: null };
  },
}));
const mockComposer = { stashFailedDraftForThread: jest.fn() };
jest.mock("@/features/chat/context/ComposerDraftContext", () => ({ useComposerDraftApiOptional: () => mockComposer }));


const mockHandleFirstReply = jest.fn();
const setChatId = jest.fn();
const setMessages = jest.fn();

const title = { awaitTitle: jest.fn(), handleFirstReply: mockHandleFirstReply };

function Probe() {
  const metadata = useChatMetadata(null);
  const chatView = useChatViewVersion("chat-1");
  const result = useChatRouteLoader({
    view: chatView,
    token: "token",
    routeChatId: "chat-1",
    routeHighlightMessage: undefined,
    router: { setParams: jest.fn() } as never,
    draft: {
      draftChatIdRef: { current: null },
      draftProjectIdRef: { current: null },
      draftQuizModeRef: { current: null },
      skipLoadForChatIdRef: { current: null },
      creatingRef: { current: false },
      discardEmptyChat: jest.fn(),
      clearDraftChat: jest.fn(),
      prepareDraftChat: jest.fn(),
    } as never,
    chatId: null,
    setChatId,
    editThread: setMessages,
    messages: [],
    streaming: false,
    stopGeneration: jest.fn(),
    listRef: { current: null },
    metadata, title,
    showActionBanner: jest.fn(),
    t: (key) => key,
  });
  return <Text>{result.chatLoading ? "loading" : "ready"}</Text>;
}

describe("useChatRouteLoader", () => {
  beforeEach(async () => {
    jest.clearAllMocks();
    await clearAllCachedChatMessages();
    mockSession = 0;
    mockRevision = 0;
    (getCachedChat as jest.Mock).mockReturnValue(undefined);
    (readCachedChatMessages as jest.Mock).mockResolvedValue(null);
    (api.getChat as jest.Mock).mockResolvedValue({
      id: "chat-1",
      title: "Loaded",
      pinned: true,
      archived: false,
      project_id: "project-1",
    });
    (api.listMessages as jest.Mock).mockResolvedValue({
      messages: [{ id: "m1", role: "assistant", content: "Hello" }],
      has_more: false,
    });
  });

  it("skips GET /chats/{id} when the drawer list already has the row", async () => {
    (getCachedChat as jest.Mock).mockReturnValue({
      id: "chat-1",
      title: "From drawer",
      pinned: false,
      archived: false,
      project_id: null,
    });
    await act(async () => {
      render(<Probe />);
    });
    await waitFor(() => {
      expect(api.listMessages).toHaveBeenCalledWith("token", "chat-1", { limit: 40, signal: expect.any(AbortSignal) });
    });
    expect(api.getChat).not.toHaveBeenCalled();
  });

  it("revalidates a cached transcript when reopening a chat", async () => {
    (getCachedChat as jest.Mock).mockReturnValue({
      id: "chat-1",
      title: "From drawer",
      pinned: false,
      archived: false,
      project_id: null,
    });
    (readCachedChatMessages as jest.Mock).mockResolvedValue({
      messages: [{ id: "m1", role: "assistant", content: "Hello" }],
      has_more: false,
      cached_at: new Date(Date.now() - 60_000).toISOString(),
    });
    await act(async () => {
      render(<Probe />);
    });
    await waitFor(() => {
      expect(setChatId).toHaveBeenCalledWith("chat-1");
    });
    expect(api.getChat).not.toHaveBeenCalled();
    expect(api.listMessages).toHaveBeenCalledWith("token", "chat-1", { limit: 40, signal: expect.any(AbortSignal) });
  });

  it("loads chat metadata and messages together for the route", async () => {
    await act(async () => {
      render(<Probe />);
    });

    await waitFor(() => {
      expect(api.getChat).toHaveBeenCalledWith("token", "chat-1", { signal: expect.any(AbortSignal) });
      expect(api.listMessages).toHaveBeenCalledWith("token", "chat-1", { limit: 40, signal: expect.any(AbortSignal) });
      expect(setChatId).toHaveBeenCalledWith("chat-1");
    });
  });

  it("leaves an in-flight turn running when New chat is tapped", async () => {
    const stopGeneration = jest.fn();
    const setParams = jest.fn();
    let startNewChat: ((opts?: { force?: boolean }) => void) | undefined;
    function StreamingProbe() {
      const metadata = useChatMetadata("open-1");
      const chatView = useChatViewVersion("open-1");
      const result = useChatRouteLoader({
        view: chatView,
        token: "token",
        routeChatId: "open-1",
        routeHighlightMessage: undefined,
        router: { setParams } as never,
        draft: {
          draftChatIdRef: { current: null },
          draftProjectIdRef: { current: null },
          draftQuizModeRef: { current: null },
          skipLoadForChatIdRef: { current: "open-1" },
          creatingRef: { current: false },
          discardEmptyChat: jest.fn(),
          clearDraftChat: jest.fn(),
          prepareDraftChat: jest.fn(),
        } as never,
        chatId: "open-1",
        setChatId,
        editThread: setMessages,
        messages: [
          {
            id: "u1",
            role: "user",
            content: "Tell me a long story",
            model: null,
            created_at: "t",
          },
          {
            id: "streaming",
            role: "assistant",
            content: "Once upon",
            model: null,
            created_at: "t",
          },
        ],
        streaming: true,
        stopGeneration,
        listRef: { current: null },
        metadata, title,
        showActionBanner: jest.fn(),
        t: (key) => key,
      });
      useLayoutEffect(() => { startNewChat = result.startNewChat; });
      return <Text>ready</Text>;
    }
    await act(async () => {
      render(<StreamingProbe />);
    });
    await act(async () => {
      startNewChat?.();
    });
    expect(stopGeneration).not.toHaveBeenCalled();
    expect(mockHandleFirstReply).toHaveBeenCalledWith({
      chatId: "open-1", firstUserText: "Tell me a long story", titleOnStream: false,
    });
    expect(setChatId).toHaveBeenCalledWith(null);
    expect(setMessages).toHaveBeenCalledWith([], "view_cleared");
    expect(setParams).toHaveBeenCalledWith({ chatId: undefined });
  });

  it("stops an in-flight turn when New chat is forced (deleted chat)", async () => {
    const stopGeneration = jest.fn();
    let startNewChat: ((opts?: { force?: boolean }) => void) | undefined;
    function DeletedProbe() {
      const metadata = useChatMetadata("open-1");
      const chatView = useChatViewVersion("open-1");
      const result = useChatRouteLoader({
        view: chatView,
        token: "token",
        routeChatId: "open-1",
        routeHighlightMessage: undefined,
        router: { setParams: jest.fn() } as never,
        draft: {
          draftChatIdRef: { current: null },
          draftProjectIdRef: { current: null },
          draftQuizModeRef: { current: null },
          skipLoadForChatIdRef: { current: "open-1" },
          creatingRef: { current: false },
          discardEmptyChat: jest.fn(),
          clearDraftChat: jest.fn(),
          prepareDraftChat: jest.fn(),
        } as never,
        chatId: "open-1",
        setChatId,
        editThread: setMessages,
        messages: [
          {
            id: "u1",
            role: "user",
            content: "hi",
            model: null,
            created_at: "t",
          },
        ],
        streaming: true,
        stopGeneration,
        listRef: { current: null },
        metadata, title,
        showActionBanner: jest.fn(),
        t: (key) => key,
      });
      useLayoutEffect(() => { startNewChat = result.startNewChat; });
      return <Text>ready</Text>;
    }
    await act(async () => {
      render(<DeletedProbe />);
    });
    await act(async () => {
      startNewChat?.({ force: true });
    });
    expect(stopGeneration).toHaveBeenCalled();
    expect(mockHandleFirstReply).not.toHaveBeenCalled();
  });
});


function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((done, fail) => { resolve = done; reject = fail; });
  return { promise, resolve, reject };
}

const message = (id: string, content: string): Message => ({
  id, content, role: "assistant", model: null, created_at: "2026-01-01T00:00:00Z",
});
/** The loader's state and the chat's title and flags it sets, as the screen reads them. */
let routeState: ReturnType<typeof useChatRouteLoader> & ChatMetadata;
let visibleMessages: Message[];
const routeDraft = {
  draftChatIdRef: { current: null },
  draftProjectIdRef: { current: null },
  skipLoadForChatIdRef: { current: null },
  creatingRef: { current: false },
  discardEmptyChat: jest.fn(),
  clearDraftChat: jest.fn(),
};
const banner = jest.fn();
const translate = (key: string) => key;
let setThread: React.Dispatch<React.SetStateAction<Message[]>>;
/** `useChat`'s view of the thread's pageable ends, as the route loader keeps it. */
const pageEdges = { current: { older: false, newer: false } };
function useRouteProbe(routeId: string, token: string, streaming: boolean) {
  const [chatId, updateChatId] = useState<string | null>(null);
  const [messages, updateMessages] = useState<Message[]>([]);
  const metadata = useChatMetadata(chatId);
  const chatView = useChatViewVersion(routeId);
  const result = useChatRouteLoader({
    view: chatView,
    token, routeChatId: routeId, routeHighlightMessage: undefined,
    router: { setParams: jest.fn() } as never,
    draft: routeDraft as never,
    chatId, setChatId: updateChatId, messages, editThread: updateMessages,
    streaming, stopGeneration: jest.fn(), listRef: { current: null }, metadata, title,
    showActionBanner: banner, t: translate, pageEdgesRef: pageEdges,
  });
  useLayoutEffect(() => { routeState = { ...result, ...metadata }; visibleMessages = messages; });
  useLayoutEffect(() => { setThread = updateMessages; }, [updateMessages]);
  return { result, messages };
}
function RouteProbe({ routeId, token = "token", streaming = false }: {
  routeId: string;
  token?: string;
  streaming?: boolean;
}) {
  const { result } = useRouteProbe(routeId, token, streaming);
  return <Text>{result.chatLoading ? "loading" : "ready"}</Text>;
}

// Review of #2838: the wiring from a route open's page to the opened-turn follow had no test.
describe("a chat opened while its reply is still coming", () => {
  const recent = () => new Date(Date.now() - 5_000).toISOString();
  const serverId = "0190a000-0000-7000-8000-000000000003";

  function LiveProbe({ follow, streaming = false }: { follow: jest.Mock; streaming?: boolean }) {
    const metadata = useChatMetadata(null);
    const [chatId, setLiveChatId] = useState<string | null>(null);
    const [messages, setLiveMessages] = useState<Message[]>([]);
    const chatView = useChatViewVersion("chat-1");
    const result = useChatRouteLoader({
      view: chatView,
      token: "token", routeChatId: "chat-1", routeHighlightMessage: undefined,
      router: { setParams: jest.fn() } as never,
      draft: {
        draftChatIdRef: { current: null }, draftProjectIdRef: { current: null }, draftQuizModeRef: { current: null },
        skipLoadForChatIdRef: { current: null }, creatingRef: { current: false },
        discardEmptyChat: jest.fn(), clearDraftChat: jest.fn(), prepareDraftChat: jest.fn(),
      } as never,
      chatId, setChatId: setLiveChatId as never, editThread: setLiveMessages as never, messages, streaming,
      stopGeneration: jest.fn(), followOpenedTurn: follow, listRef: { current: null }, metadata, title,
      showActionBanner: jest.fn(), t: (key) => key,
    });
    return <Text>{result.chatLoading ? "loading" : "ready"}</Text>;
  }

  beforeEach(async () => {
    jest.clearAllMocks();
    await clearAllCachedChatMessages();
    (getCachedChat as jest.Mock).mockReturnValue({ id: "chat-1", title: "T", pinned: false, archived: false, project_id: null });
    (readCachedChatMessages as jest.Mock).mockResolvedValue(null);
    (api.listMessages as jest.Mock).mockResolvedValue({
      messages: [{ id: serverId, role: "user", content: "Why is the sky blue?", model: null, created_at: recent() }],
      has_more: false,
    });
  });

  it("follows the reply once the page that ends on the user's question has loaded", async () => {
    const follow = jest.fn();
    await act(async () => { render(<LiveProbe follow={follow} />); });
    await waitFor(() => expect(follow).toHaveBeenCalledWith(serverId));
    expect(follow).toHaveBeenCalledTimes(1);
  });

  it("follows nothing while a turn of this view is under way", async () => {
    const follow = jest.fn();
    await act(async () => { render(<LiveProbe follow={follow} streaming />); });
    await waitFor(() => expect(api.listMessages).toHaveBeenCalled());
    await act(async () => { await Promise.resolve(); });
    expect(follow).not.toHaveBeenCalled();
  });
});

describe("chat history navigation races", () => {
  const current = message("11111111-1111-1111-1111-111111111111", "A current");
  beforeEach(async () => {
    jest.clearAllMocks();
    await clearAllCachedChatMessages();
    mockSession = 0;
    mockRevision = 0;
    (getCachedChat as jest.Mock).mockReturnValue(undefined);
    (readCachedChatMessages as jest.Mock).mockResolvedValue(null);
    (api.getChat as jest.Mock).mockImplementation(async (_token, id) => ({
      id, title: id, pinned: false, archived: false, project_id: null,
    }));
    (api.listMessages as jest.Mock).mockResolvedValue({ messages: [current], has_more: true });
  });

  it.each([false, true])("ignores older pages after navigation (return to A: %s)", async (returnToA) => {
    const page = deferred<{ messages: Message[]; has_more: boolean }>();
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    (api.listMessages as jest.Mock).mockReturnValueOnce(page.promise);
    let loading!: Promise<void>;
    await act(async () => { loading = routeState.loadOlderMessages(); });
    const other = message("22222222-2222-2222-2222-222222222222", "Current route only");
    (api.listMessages as jest.Mock).mockResolvedValue({ messages: [other], has_more: false });
    await view.rerender(<RouteProbe routeId="chat-b" />);
    await waitFor(() => expect(visibleMessages).toEqual([other]));
    if (returnToA) {
      await view.rerender(<RouteProbe routeId="chat-a" />);
      await waitFor(() => expect(routeState.chatLoading).toBe(false));
    }
    await act(async () => {
      page.resolve({ messages: [message("old-a", "A older")], has_more: true });
      await loading;
    });
    expect(visibleMessages).toEqual([other]);
    expect(routeState.hasMoreOlder).toBe(false);
  });

  // Network audit 2026-12-05: switching through chats left each one's page read running.
  it("stops the read of a chat switched past before its page landed", async () => {
    const page = deferred<{ messages: Message[]; has_more: boolean }>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(page.promise);
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(api.listMessages).toHaveBeenCalledTimes(1));
    const signal = (api.listMessages as jest.Mock).mock.calls[0][2].signal as AbortSignal;
    expect(signal.aborted).toBe(false);
    await view.rerender(<RouteProbe routeId="chat-b" />);
    expect(signal.aborted).toBe(true);
    await act(async () => { page.resolve({ messages: [], has_more: false }); });
  });

  it("rejects a retained pagination callback from a previous route", async () => {
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    const loadA = routeState.loadOlderMessages;
    await view.rerender(<RouteProbe routeId="chat-b" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    (api.listMessages as jest.Mock).mockClear();
    await act(async () => { await loadA(); });
    expect(api.listMessages).not.toHaveBeenCalled();
  });

  it("requests a history page only once for rapid repeated scroll events", async () => {
    const page = deferred<{ messages: Message[]; has_more: boolean }>();
    await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    (api.listMessages as jest.Mock).mockClear().mockReturnValue(page.promise);
    let first!: Promise<void>;
    let second!: Promise<void>;
    await act(async () => {
      first = routeState.loadOlderMessages();
      second = routeState.loadOlderMessages();
    });
    expect(api.listMessages).toHaveBeenCalledTimes(1);
    await act(async () => {
      page.resolve({ messages: [message("old-a", "A older")], has_more: false });
      await Promise.all([first, second]);
    });
    expect(visibleMessages.map((m) => m.content)).toEqual(["A older", "A current"]);
  });

  it("shows cached history immediately and replaces it with the saved latest turn", async () => {
    const page = deferred<{ messages: Message[]; has_more: boolean }>();
    (readCachedChatMessages as jest.Mock).mockResolvedValue({
      messages: [current], has_more: false, cached_at: new Date().toISOString(),
    });
    (api.listMessages as jest.Mock).mockReturnValue(page.promise);
    await render(<RouteProbe routeId="chat-a" />);
    expect(visibleMessages).toEqual([current]);
    const reply = message("new-reply", "Latest saved answer");
    await act(async () => {
      page.resolve({ messages: [current, reply], has_more: false });
    });
    expect(visibleMessages).toEqual([current, reply]);
    expect(routeState.chatLoading).toBe(false);
  });

  it("preserves the loaded conversation across an access-token refresh", async () => {
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    (api.listMessages as jest.Mock).mockClear();
    (readCachedChatMessages as jest.Mock).mockClear();
    await view.rerender(<RouteProbe routeId="chat-a" token="refreshed" />);
    expect(visibleMessages).toEqual([current]);
    expect(api.listMessages).not.toHaveBeenCalled();
    expect(readCachedChatMessages).not.toHaveBeenCalled();
  });

  it("ignores a history response immediately after logout, before React rerenders", async () => {
    const page = deferred<{ messages: Message[]; has_more: boolean }>();
    (api.listMessages as jest.Mock).mockReturnValue(page.promise);
    await render(<RouteProbe routeId="chat-a" />);
    mockSession++;
    await act(async () => { page.resolve({ messages: [current], has_more: false }); });
    expect(visibleMessages).toEqual([]);
    expect(keepCachedChatPage).not.toHaveBeenCalled();
  });

  it("applies drawer metadata immediately and keeps it when an older load completes", async () => {
    const page = deferred<{ messages: Message[]; has_more: boolean }>();
    (api.listMessages as jest.Mock).mockReturnValue(page.promise);
    await render(<RouteProbe routeId="chat-a" />);
    const updated = { id: "chat-a", title: "Manual title", pinned: true, archived: false, project_id: null };
    await act(async () => {
      mockRevision++;
      (getCachedChat as jest.Mock).mockReturnValue(updated);
      mockChatChange?.("chat-a", updated);
    });
    expect(routeState.chatTitle).toBe("Manual title");
    expect(routeState.pinned).toBe(true);
    await act(async () => { page.resolve({ messages: [current], has_more: false }); });
    expect(routeState.chatTitle).toBe("Manual title");
    expect(routeState.pinned).toBe(true);
    expect(visibleMessages).toEqual([current]);
  });

  it("cannot restore a deleted conversation before route params rerender", async () => {
    const page = deferred<{ messages: Message[]; has_more: boolean }>();
    (api.listMessages as jest.Mock).mockReturnValue(page.promise);
    await render(<RouteProbe routeId="chat-a" />);
    await act(async () => { routeState.startNewChat({ force: true }); });
    await act(async () => { page.resolve({ messages: [current], has_more: false }); });
    expect(visibleMessages).toEqual([]);
    expect(routeState.chatTitle).toBeNull();
    expect(keepCachedChatPage).not.toHaveBeenCalled();
  });

  it("clears cached history when the server confirms the chat is gone, and says so once", async () => {
    const deleted: string[] = [];
    const stopDeleted = onAppEvent("chatsDeleted", ({ chatIds }) => void deleted.push(...chatIds));
    const told: string[] = [];
    const stopTold = subscribeChatGone((chatId) => void told.push(chatId));
    try {
      (readCachedChatMessages as jest.Mock).mockResolvedValue({ messages: [current], has_more: true });
      (api.listMessages as jest.Mock).mockRejectedValue(new ApiRequestError(404, "Gone"));
      await render(<RouteProbe routeId="chat-a" />);
      await waitFor(() => expect(routeState.chatLoading).toBe(false));
      expect(visibleMessages).toEqual([]);
      // Its row, saved thread and files go as a delete takes them (chatsDeleted clears the thread).
      expect(deleted).toEqual(["chat-a"]);
      expect(told).toEqual(["chat-a"]);
    } finally {
      stopDeleted();
      stopTold();
    }
  });

  it.each(["home", "new chat"])("leaves no chat on screen on %s: no thread, title, pin or older page", async (via) => {
    (api.getChat as jest.Mock).mockImplementation(async (_token, id) => ({
      id, title: "Trip", pinned: true, archived: true, project_id: null,
    }));
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    expect(routeState).toMatchObject({ chatTitle: "Trip", pinned: true, archived: true, hasMoreOlder: true });
    expect(visibleMessages).toEqual([current]);

    if (via === "home") await view.rerender(<RouteProbe routeId={undefined as unknown as string} />);
    else await act(async () => routeState.startNewChat());
    expect(visibleMessages).toEqual([]);
    expect(routeState).toMatchObject({
      chatTitle: null, pinned: false, archived: false, hasMoreOlder: false, chatLoading: false,
    });
  });

  it("keeps cached history during a temporary service failure", async () => {
    (readCachedChatMessages as jest.Mock).mockResolvedValue({ messages: [current], has_more: true });
    (api.listMessages as jest.Mock).mockRejectedValue(new ApiRequestError(503, "Unavailable"));
    await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    expect(visibleMessages).toEqual([current]);
    expect(clearCachedChatMessages).not.toHaveBeenCalled();
  });

});

const uuid = (n: number) => `0190a000-0000-7000-8000-${String(n).padStart(12, "0")}`;
const userRow = (id: string, content: string): Message => ({ ...message(id, content), role: "user" });
const listedChat = (id: string, updatedAt = "2026-01-01T00:00:00Z") => ({
  id, title: id, model: "auto", pinned: false, archived: false, created_at: updatedAt, updated_at: updatedAt,
});
type Page = { messages: Message[]; has_more: boolean };

const renders = new Map<string, number>();
const CountedRow = memo(function CountedRow({ item }: { item: Message }) {
  renders.set(item.id, (renders.get(item.id) ?? 0) + 1);
  return <Text>{item.content}</Text>;
});
function ListProbe({ routeId }: { routeId: string }) {
  const { messages } = useRouteProbe(routeId, "token", false);
  return <>{messages.map((item) => <CountedRow key={item.id} item={item} />)}</>;
}

describe("opening a chat", () => {
  // An outage one test began would leave every later kept page stale.
  beforeEach(() => resetOutagesForTest());
  it("fills the missing middle before joining a disjoint foreground page", async () => {
    const rows = Array.from({ length: 200 }, (_, i) => message(uuid(i + 1), String(i)));
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    await act(async () => { setThread(rows.slice(0, 120)); });
    (api.listMessages as jest.Mock).mockClear()
      .mockResolvedValueOnce({ messages: rows.slice(160), has_more: true })
      .mockResolvedValueOnce({ messages: rows.slice(120, 160), has_more: true })
      .mockResolvedValueOnce({ messages: rows.slice(80, 120), has_more: true });
    jest.useFakeTimers();
    try {
      await act(async () => {
        for (const listener of appStateHandlers) listener("background");
        await jest.advanceTimersByTimeAsync(60_000);
        for (const listener of appStateHandlers) listener("active");
        await jest.advanceTimersByTimeAsync(30_000);
      });
      expect(visibleMessages.map((m) => m.id)).toEqual(rows.map((m) => m.id));
      expect((api.listMessages as jest.Mock).mock.calls.slice(1).map((call) => call[2].before)).toEqual([uuid(161), uuid(121)]);
    } finally {
      jest.useRealTimers();
      await view.unmount();
    }
  });

  it.each([true, false])("merges a single deferred refresh on return and reconnect, streaming=%s", async (busy) => {
    const rows = Array.from({ length: 120 }, (_, i) => i % 2 ? message(uuid(i + 1), "A") : userRow(uuid(i + 1), "Q"));
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    await act(async () => { setThread(rows); });
    await view.rerender(<RouteProbe routeId="chat-a" streaming={busy} />);
    const latest = [...rows.slice(-40, -1), message(uuid(120), "Updated")];
    (api.listMessages as jest.Mock).mockClear().mockResolvedValue({ messages: latest, has_more: true });
    jest.useFakeTimers();
    try {
      await act(async () => {
        for (const listener of appStateHandlers) listener("background");
        await jest.advanceTimersByTimeAsync(60_000);
        reportDisconnected();
        for (const listener of appStateHandlers) listener("active");
        reportReconnected();
        await jest.advanceTimersByTimeAsync(11_000);
      });
      if (busy) expect(api.listMessages).not.toHaveBeenCalled();
      await view.rerender(<RouteProbe routeId="chat-a" />);
      await act(async () => { await jest.advanceTimersByTimeAsync(30_000); });
      expect(visibleMessages).toHaveLength(120);
      expect(visibleMessages[25]).toBe(rows[25]);
      expect(visibleMessages[119].content).toBe("Updated");
      expect(api.listMessages).toHaveBeenCalledTimes(1);
    } finally {
      jest.useRealTimers();
    }
  });

  // A server refusing reads after an outage names when to come back: the page is read again then,
  // not at the 5 s backoff.
  it.each([true, false])("retries a foreground read only while active, backgrounded %s", async (backgrounded) => {
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    (api.listMessages as jest.Mock).mockClear()
      .mockRejectedValueOnce(new ApiRequestError(429, "", 60_000))
      .mockResolvedValue({ messages: [hello, answer], has_more: false });
    jest.useFakeTimers();
    const foreground = async () => {
      for (const listener of [...appStateHandlers]) listener("background");
      for (const listener of [...appStateHandlers]) listener("active");
      await jest.advanceTimersByTimeAsync(10);
    };
    try {
      await act(async () => { await jest.advanceTimersByTimeAsync(60_000); });
      await act(foreground);
      await act(foreground);
      expect(api.listMessages).toHaveBeenCalledTimes(1);
      if (backgrounded) {
        await act(async () => {
          for (const listener of [...appStateHandlers]) listener("background");
          await jest.advanceTimersByTimeAsync(65_000);
        });
        expect(api.listMessages).toHaveBeenCalledTimes(1);
        await act(foreground);
      }
      await act(async () => { await jest.advanceTimersByTimeAsync(60_000); });
      expect(api.listMessages).toHaveBeenCalledTimes(2);
    } finally {
      jest.useRealTimers();
      await view.unmount();
    }
  });

  // Review of #3190: a foreground read held for a reply under way went without the scheduler's
  // signal, so leaving the chat left its request running.
  it("cancels a foreground read held for a reply when the chat is left", async () => {
    const view = await render(<RouteProbe routeId="chat-a" streaming />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    let signal: AbortSignal | undefined; // The held read's: chat-b's open reads with its own.
    (api.listMessages as jest.Mock).mockClear().mockImplementation((_token, _id, opts: { signal?: AbortSignal }) => {
      signal ??= opts.signal;
      return new Promise(() => undefined);
    });
    await act(async () => {
      for (const listener of [...appStateHandlers]) listener("background");
      for (const listener of [...appStateHandlers]) listener("active");
    });
    expect(api.listMessages).not.toHaveBeenCalled();
    await view.rerender(<RouteProbe routeId="chat-a" />); // The reply ends: the held read goes.
    await waitFor(() => expect(api.listMessages).toHaveBeenCalled());
    expect(signal?.aborted).toBe(false);
    await view.rerender(<RouteProbe routeId="chat-b" />);
    expect(signal?.aborted).toBe(true);
    await view.unmount();
  });

  // Review of #3190: a refreshed access token ran the foreground listener's cleanup, and a read
  // owed to the same chat and account was dropped.
  it("keeps a foreground read owed across a refreshed access token", async () => {
    const view = await render(<RouteProbe routeId="chat-a" streaming />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    (api.listMessages as jest.Mock).mockClear();
    await act(async () => {
      for (const listener of [...appStateHandlers]) listener("background");
      for (const listener of [...appStateHandlers]) listener("active");
    });
    await view.rerender(<RouteProbe routeId="chat-a" token="token-2" streaming />);
    expect(api.listMessages).not.toHaveBeenCalled();
    await view.rerender(<RouteProbe routeId="chat-a" token="token-2" />);
    await waitFor(() => expect(api.listMessages).toHaveBeenCalledWith("token-2", "chat-a", expect.anything()));
    await view.unmount();
  });

  it("reads the page again after a refused reconnect read only once its Retry-After has passed", async () => {
    const rows = [userRow(uuid(1), "Q"), message(uuid(2), "A")];
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    await act(async () => { setThread(rows); });
    (api.listMessages as jest.Mock).mockClear()
      .mockRejectedValueOnce(new ApiRequestError(503, "", 60_000))
      .mockResolvedValue({ messages: rows, has_more: false });
    jest.useFakeTimers();
    jest.spyOn(Math, "random").mockReturnValue(0); // The reconnect read goes at once, not spread.
    try {
      await act(async () => {
        await jest.advanceTimersByTimeAsync(60_000); // The outage starts after the page was read.
        reportDisconnected();
        reportReconnected();
        await jest.advanceTimersByTimeAsync(1_000);
      });
      expect(api.listMessages).toHaveBeenCalledTimes(1);
      await act(async () => {
        for (const listener of [...appStateHandlers]) listener("background");
        for (const listener of [...appStateHandlers]) listener("active");
        await jest.advanceTimersByTimeAsync(58_000);
      });
      expect(api.listMessages).toHaveBeenCalledTimes(1);
      await act(async () => { await jest.advanceTimersByTimeAsync(2_000); });
      expect(api.listMessages).toHaveBeenCalledTimes(2);
    } finally {
      jest.spyOn(Math, "random").mockRestore();
      jest.useRealTimers();
      await view.unmount();
    }
  });

  // Review of #3190: a page read sent before the connection was lost and landing after it counted
  // as the read the API's return asks for, so what changed during the outage stayed hidden.
  it("reads again after an outage that began while the chat's open read was out", async () => {
    const rows = [userRow(uuid(1), "Q"), message(uuid(2), "A")];
    let land: (page: Page) => void = () => {};
    (api.listMessages as jest.Mock).mockClear()
      .mockImplementationOnce(() => new Promise((resolve) => { land = resolve; }))
      .mockResolvedValue({ messages: rows, has_more: false });
    jest.useFakeTimers();
    jest.spyOn(Math, "random").mockReturnValue(0);
    try {
      const view = await render(<RouteProbe routeId="chat-a" />);
      await act(async () => {
        reportDisconnected();
        reportReconnected();
        land({ messages: rows, has_more: false });
        await jest.advanceTimersByTimeAsync(20_000);
      });
      expect(api.listMessages).toHaveBeenCalledTimes(2);
      await act(async () => { await jest.advanceTimersByTimeAsync(60_000); });
      expect(api.listMessages).toHaveBeenCalledTimes(2);
      await view.unmount();
    } finally {
      jest.spyOn(Math, "random").mockRestore();
      jest.useRealTimers();
    }
  });

  // Review of #3190: the API's return joined a read sent before the connection was lost again,
  // which hung: no page was read after the loss.
  it("reads the page itself after an outage rather than join a read sent before it", async () => {
    const rows = [userRow(uuid(1), "Q"), message(uuid(2), "A")];
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    (api.listMessages as jest.Mock).mockClear()
      .mockImplementationOnce(() => new Promise(() => {}))
      .mockResolvedValue({ messages: rows, has_more: false });
    jest.useFakeTimers();
    jest.spyOn(Math, "random").mockReturnValue(0);
    try {
      await act(async () => {
        reportDisconnected();
        reportReconnected();
        await jest.advanceTimersByTimeAsync(0);
      });
      expect(api.listMessages).toHaveBeenCalledTimes(1);
      await act(async () => {
        reportDisconnected();
        reportReconnected();
        await jest.advanceTimersByTimeAsync(0);
      });
      // At once, not when the first read's tries run out.
      expect(api.listMessages).toHaveBeenCalledTimes(2);
      await view.unmount();
    } finally {
      jest.spyOn(Math, "random").mockRestore();
      jest.useRealTimers();
    }
  });

  // The same, for a return's read still out when the connection drops: the API's return reads
  // the page itself at once, not when that read gives up.
  it("reads the page itself after an outage rather than join a return's read sent before it", async () => {
    const rows = [userRow(uuid(1), "Q"), message(uuid(2), "A")];
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    (api.listMessages as jest.Mock).mockClear()
      .mockImplementationOnce(() => new Promise(() => {}))
      .mockResolvedValue({ messages: rows, has_more: false });
    jest.useFakeTimers();
    jest.spyOn(Math, "random").mockReturnValue(0);
    try {
      await act(async () => {
        for (const listener of appStateHandlers) listener("background");
        await jest.advanceTimersByTimeAsync(60_000);
        for (const listener of appStateHandlers) listener("active");
        await jest.advanceTimersByTimeAsync(0);
      });
      expect(api.listMessages).toHaveBeenCalledTimes(1);
      await act(async () => {
        reportDisconnected();
        reportReconnected();
        await jest.advanceTimersByTimeAsync(0);
      });
      expect(api.listMessages).toHaveBeenCalledTimes(2);
      await view.unmount();
    } finally {
      jest.spyOn(Math, "random").mockRestore();
      jest.useRealTimers();
    }
  });

  // A read is dated when it was sent: one sent before the outage that lands after it holds a page
  // from before, and the API's return still reads the chat.
  it("reads the page on the API's return when a read sent before the outage lands during it", async () => {
    const rows = [userRow(uuid(1), "Q"), message(uuid(2), "A")];
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    let land = () => {};
    (api.listMessages as jest.Mock).mockClear()
      .mockImplementationOnce(() => new Promise((resolve) => { land = () => resolve({ messages: rows, has_more: false }); }))
      .mockResolvedValue({ messages: rows, has_more: false });
    jest.useFakeTimers();
    jest.spyOn(Math, "random").mockReturnValue(0);
    try {
      await act(async () => {
        for (const listener of appStateHandlers) listener("background");
        await jest.advanceTimersByTimeAsync(60_000);
        for (const listener of appStateHandlers) listener("active");
        await jest.advanceTimersByTimeAsync(0);
      });
      expect(api.listMessages).toHaveBeenCalledTimes(1);
      await act(async () => {
        reportDisconnected();
        land();
        await jest.advanceTimersByTimeAsync(0);
      });
      await act(async () => {
        reportReconnected();
        await jest.advanceTimersByTimeAsync(20_000);
      });
      expect(api.listMessages).toHaveBeenCalledTimes(2);
      await view.unmount();
    } finally {
      jest.spyOn(Math, "random").mockRestore();
      jest.useRealTimers();
    }
  });

  // Review of #3190: while a Library window shows an older part of the chat, the reconnect read
  // waits (a read then would have spent its tries in ~15 s); the window ended by a page sent
  // before the outage, the newest page is read once.
  it("reads the newest page once after a Library window ends on a newer page sent before the outage", async () => {
    const rows = [userRow(uuid(1), "Q"), message(uuid(2), "A")];
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    (api.listMessages as jest.Mock).mockClear()
      .mockResolvedValueOnce({ messages: rows.slice(0, 1), has_more: false, has_more_after: true });
    await act(async () => { await mockOpenAround(uuid(1)); });
    let landNewer = () => {};
    (api.listMessages as jest.Mock).mockClear()
      .mockImplementationOnce(() => new Promise((resolve) => {
        landNewer = () => resolve({ messages: rows.slice(1), has_more: false, has_more_after: false });
      }))
      .mockResolvedValue({ messages: rows, has_more: false });
    jest.useFakeTimers();
    jest.spyOn(Math, "random").mockReturnValue(0);
    try {
      await act(async () => {
        void routeState.newerPage?.load(); // Sent before the outage...
        reportDisconnected();
        reportReconnected();
        await jest.advanceTimersByTimeAsync(20_000);
      });
      expect(api.listMessages).toHaveBeenCalledTimes(1); // Held: the window is still shown.
      await act(async () => {
        landNewer(); // ...landing after it: the window ends, and is no read since the loss.
        await jest.advanceTimersByTimeAsync(10_000);
      });
      expect(api.listMessages).toHaveBeenCalledTimes(2);
      await act(async () => { await jest.advanceTimersByTimeAsync(60_000); });
      expect(api.listMessages).toHaveBeenCalledTimes(2);
    } finally {
      jest.spyOn(Math, "random").mockRestore();
      jest.useRealTimers();
      await view.unmount();
    }
  });

  // Review of #3190: restored turns are placed by the thread's pageable ends; nothing held the
  // loader to keeping them for useChat.
  it("keeps the thread's pageable ends for useChat as a window opens and reaches the end", async () => {
    const rows = [userRow(uuid(1), "Q"), message(uuid(2), "A")];
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    expect(pageEdges.current).toEqual({ older: false, newer: false });
    (api.listMessages as jest.Mock).mockClear()
      .mockResolvedValueOnce({ messages: rows.slice(0, 1), has_more: true, has_more_after: true })
      .mockResolvedValueOnce({ messages: rows.slice(1), has_more: false, has_more_after: false });
    await act(async () => { await mockOpenAround(uuid(1)); });
    expect(pageEdges.current).toEqual({ older: true, newer: true });
    await act(async () => { await routeState.newerPage?.load(); });
    expect(pageEdges.current).toEqual({ older: true, newer: false });
    await view.unmount();
  });

  it("holds a reconnect read through a Library window, then reads the newest page once", async () => {
    const rows = [userRow(uuid(1), "Q"), message(uuid(2), "A")];
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    (api.listMessages as jest.Mock).mockClear()
      .mockResolvedValueOnce({ messages: rows, has_more: false, has_more_after: true });
    await act(async () => { await mockOpenAround(uuid(1)); });
    let landJump = () => {};
    (api.listMessages as jest.Mock).mockClear()
      .mockImplementationOnce(() => new Promise((resolve) => {
        landJump = () => resolve({ messages: rows, has_more: false, has_more_after: false });
      }))
      .mockResolvedValue({ messages: rows, has_more: false });
    jest.useFakeTimers();
    jest.spyOn(Math, "random").mockReturnValue(0);
    try {
      await act(async () => {
        await jest.advanceTimersByTimeAsync(60_000);
        void routeState.jumpToLatest(); // Sent before the outage...
        reportDisconnected();
        reportReconnected();
        await jest.advanceTimersByTimeAsync(20_000);
      });
      expect(api.listMessages).toHaveBeenCalledTimes(1); // Held: the window is still shown.
      await act(async () => {
        landJump(); // ...and landing after it: the window ends.
        await jest.advanceTimersByTimeAsync(10_000);
      });
      expect(api.listMessages).toHaveBeenCalledTimes(2);
      await act(async () => { await jest.advanceTimersByTimeAsync(60_000); });
      expect(api.listMessages).toHaveBeenCalledTimes(2);
    } finally {
      jest.spyOn(Math, "random").mockRestore();
      jest.useRealTimers();
      await view.unmount();
    }
  });

  // A reconnect read held while a reply streams, then a drawer tap opens chat B: the read of A,
  // the chat being left, never goes.
  it("drops a held reconnect read of the chat the route is leaving", async () => {
    const rows = [userRow(uuid(1), "Q"), message(uuid(2), "A")];
    const view = await render(<RouteProbe routeId="chat-a" streaming />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    await act(async () => { setThread(rows); });
    (api.listMessages as jest.Mock).mockClear().mockResolvedValue({ messages: rows, has_more: false });
    jest.useFakeTimers();
    jest.spyOn(Math, "random").mockReturnValue(0);
    try {
      await act(async () => {
        await jest.advanceTimersByTimeAsync(60_000);
        reportDisconnected();
        reportReconnected();
        await jest.advanceTimersByTimeAsync(1_000);
      });
      expect(api.listMessages).not.toHaveBeenCalled(); // Held: a reply is streaming.
      await view.rerender(<RouteProbe routeId="chat-b" />);
      await act(async () => { await jest.advanceTimersByTimeAsync(30_000); });
      const readsOfA = (api.listMessages as jest.Mock).mock.calls.filter((call) => call[1] === "chat-a");
      expect(readsOfA).toEqual([]);
    } finally {
      jest.spyOn(Math, "random").mockRestore();
      jest.useRealTimers();
      await view.unmount();
    }
  });

  const hello = userRow(uuid(1), "Hello");
  const answer = message(uuid(2), "Hi there");
  const sent = userRow("local-9", "Next question");
  const streamingRow = message("streaming", "");
  const picked: PendingAttachment = {
    localUri: "file:///cache/picked.jpg", contentType: "image/jpeg", fileName: "picked.jpg", kind: "image",
  };
  /** A send waiting for the page; a fresh one each time, since the page read marks the turns it hands back. */
  const heldTurn = (): PendingSend => ({
    content: "Next question",
    options: { composerDraft: { text: "Next question", attachment: picked } },
    messageId: "local-9",
    retryingRejected: false,
    dispatched: false,
  });
  const addListener = AppState.addEventListener as unknown as jest.Mock;
  const defaultAddListener = addListener.getMockImplementation();
  const appStateHandlers = new Set<(state: string) => void>();

  beforeEach(async () => {
    jest.clearAllMocks();
    await clearAllCachedChatMessages();
    resetComposerAttachmentQueueForTest();
    mockSession = 0;
    mockRevision = 0;
    appStateHandlers.clear();
    addListener.mockImplementation((_type: string, handler: (state: string) => void) => {
      appStateHandlers.add(handler);
      return { remove: () => appStateHandlers.delete(handler) };
    });
    (getCachedChat as jest.Mock).mockImplementation((id: string) => listedChat(id));
    (readCachedChatMessages as jest.Mock).mockResolvedValue({
      messages: [hello, answer], has_more: false, cached_at: "2026-01-01T00:00:00Z",
    });
    (api.getChat as jest.Mock).mockImplementation(async (_token, id) => listedChat(id));
    // Reset, not just cleared: a read a test queued but never made must not answer the next test.
    (api.listMessages as jest.Mock).mockReset();
    (api.listMessages as jest.Mock).mockResolvedValue({ messages: [hello, answer], has_more: false });
  });
  afterAll(() => addListener.mockImplementation(defaultAddListener));

  /** Open chat-a, then chat-b, both read from the server. */
  async function openAThenB() {
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    const other = [userRow(uuid(5), "Other chat"), message(uuid(6), "Other answer")];
    (api.listMessages as jest.Mock).mockImplementation(async (_token, id) => ({
      messages: id === "chat-a" ? [hello, answer] : other, has_more: false,
    }));
    await view.rerender(<RouteProbe routeId="chat-b" />);
    await waitFor(() => expect(visibleMessages).toEqual(other));
    (api.listMessages as jest.Mock).mockClear();
    (readCachedChatMessages as jest.Mock).mockClear();
    return view;
  }

  it("lets Send work on the painted cached page while the chat loads", async () => {
    (api.listMessages as jest.Mock).mockReturnValue(deferred<Page>().promise);
    await render(<RouteProbe routeId="chat-a" />);
    expect(visibleMessages).toEqual([hello, answer]);
    expect(routeState.chatLoading).toBe(true);
    expect(routeState.historyPending).toBe(false);
    // A page the server has not confirmed is never kept as fresh.
    expect(peekCachedChatPage("chat-a")).toBeNull();
  });

  it("holds Send while nothing of the chat is on screen", async () => {
    (readCachedChatMessages as jest.Mock).mockResolvedValue(null);
    (api.listMessages as jest.Mock).mockReturnValue(deferred<Page>().promise);
    await render(<RouteProbe routeId="chat-a" />);
    expect(routeState.historyPending).toBe(true);
  });

  it("holds a turn sent on the painted page until the page is merged, then lets it go", async () => {
    const page = deferred<Page>();
    (api.listMessages as jest.Mock).mockReturnValue(page.promise);
    const view = await render(<RouteProbe routeId="chat-a" />);
    let verdict: boolean | undefined;
    await act(async () => {
      setThread((prev) => [...prev, sent, streamingRow]);
      view.rerender(<RouteProbe routeId="chat-a" streaming />);
      void whenOpenedPageSettled("chat-a", heldTurn()).then((go) => { verdict = go; });
    });
    expect(verdict).toBeUndefined();
    const elsewhere = [userRow(uuid(3), "From the laptop"), message(uuid(4), "Laptop answer")];
    await act(async () => { page.resolve({ messages: [hello, answer, ...elsewhere], has_more: false }); });
    expect(verdict).toBe(true);
    expect(visibleMessages.map((m) => m.id)).toEqual([uuid(1), uuid(2), uuid(3), uuid(4), "local-9", "streaming"]);
    expect(mockComposer.stashFailedDraftForThread).not.toHaveBeenCalled();
  });

  it("shows the turn once when it settles, and reads the chat only once", async () => {
    const page = deferred<Page>();
    (api.listMessages as jest.Mock).mockReturnValue(page.promise);
    const view = await render(<RouteProbe routeId="chat-a" />);
    await act(async () => {
      setThread((prev) => [...prev, sent, streamingRow]);
      view.rerender(<RouteProbe routeId="chat-a" streaming />);
    });
    await act(async () => { page.resolve({ messages: [hello, answer], has_more: false }); });
    const reply = message(uuid(4), "Reply");
    await act(async () => {
      setThread((prev) => [...prev.filter((m) => m.id !== "streaming"), reply]);
      view.rerender(<RouteProbe routeId="chat-a" />);
    });
    // Follow-up questions land after the reply: nothing reads the chat again.
    await act(async () => {
      setThread((prev) => prev.map((m) => (m.id === reply.id ? { ...m, related_prompts: ["More?"] } : m)));
    });
    expect(visibleMessages.map((m) => m.id)).toEqual([uuid(1), uuid(2), "local-9", uuid(4)]);
    expect(api.listMessages).toHaveBeenCalledTimes(1);
    expect(peekCachedChatPage("chat-a")?.messages.map((m) => m.id)).toEqual([uuid(1), uuid(2), "local-9", uuid(4)]);
    expect(isCachedChatPageFresh("chat-a", undefined)).toBe(true);
  });

  it("needs no hold when a fresh kept page opens the chat without a read", async () => {
    const view = await openAThenB();
    await view.rerender(<RouteProbe routeId="chat-a" />);
    await expect(whenOpenedPageSettled("chat-a", heldTurn())).resolves.toBe(true);
  });

  it("hands a held turn back to New Chat's composer when the chat was deleted elsewhere", async () => {
    const page = deferred<Page>();
    (api.listMessages as jest.Mock).mockReturnValue(page.promise);
    await render(<RouteProbe routeId="chat-a" />);
    let verdict: boolean | undefined;
    void whenOpenedPageSettled("chat-a", heldTurn()).then((go) => { verdict = go; });
    (api.listMessages as jest.Mock).mockRejectedValue(new ApiRequestError(404, "Gone"));
    await act(async () => { page.reject(new ApiRequestError(404, "Gone")); });
    expect(verdict).toBe(false);
    expect(visibleMessages).toEqual([]);
    expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledWith("new", "Next question", true);
    expect(takeQueuedComposerAttachment("new")).toBe(picked);
  });

  it("lets a held turn go when the read fails for another reason", async () => {
    const page = deferred<Page>();
    (api.listMessages as jest.Mock).mockReturnValue(page.promise);
    await render(<RouteProbe routeId="chat-a" />);
    const held = whenOpenedPageSettled("chat-a", heldTurn());
    await act(async () => { page.reject(new ApiRequestError(503, "Unavailable")); });
    await expect(held).resolves.toBe(true);
    expect(visibleMessages).toEqual([hello, answer]);
  });

  it("hands a held turn back to its chat's composer when the user leaves the chat first", async () => {
    (api.listMessages as jest.Mock).mockReturnValue(deferred<Page>().promise);
    const view = await render(<RouteProbe routeId="chat-a" />);
    const held = whenOpenedPageSettled("chat-a", heldTurn());
    await view.rerender(<RouteProbe routeId="chat-b" />);
    await expect(held).resolves.toBe(false);
    expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledWith("chat-a", "Next question");
    expect(takeQueuedComposerAttachment("chat-a")).toBe(picked);
  });

  it("gives nothing of a held turn to the next account", async () => {
    (api.listMessages as jest.Mock).mockReturnValue(deferred<Page>().promise);
    const view = await render(<RouteProbe routeId="chat-a" />);
    const held = whenOpenedPageSettled("chat-a", heldTurn());
    mockSession += 1;
    await view.rerender(<RouteProbe routeId="chat-a" token="next-token" />);
    await expect(held).resolves.toBe(false);
    expect(mockComposer.stashFailedDraftForThread).not.toHaveBeenCalled();
    expect(takeQueuedComposerAttachment("chat-a")).toBeNull();
  });

  /** Paints chat-a from cache, sends a turn and lets the cap send it before `page` lands (fake timers). */
  async function sendPastTheCap(page: Promise<Page>) {
    (api.listMessages as jest.Mock).mockReturnValueOnce(page);
    const view = await render(<RouteProbe routeId="chat-a" />);
    let verdict: boolean | undefined;
    await act(async () => {
      setThread((prev) => [...prev, sent, streamingRow]);
      view.rerender(<RouteProbe routeId="chat-a" streaming />);
      void whenOpenedPageSettled("chat-a", heldTurn()).then((go) => { verdict = go; });
    });
    await act(async () => { await jest.advanceTimersByTimeAsync(OPENED_PAGE_WAIT_MS); });
    expect(verdict).toBe(true);
    return view;
  }
  const settle = () => act(async () => { for (let i = 0; i < 10; i++) await Promise.resolve(); });

  it("leaves a page that lands while a turn that went first is out unmerged, and reads the chat once it is over", async () => {
    jest.useFakeTimers();
    try {
      const page = deferred<Page>();
      const view = await sendPastTheCap(page.promise);
      // The page may already hold the turn that went out: it stays unmerged while that turn is out.
      const saved = userRow(uuid(3), "Next question");
      await act(async () => { page.resolve({ messages: [hello, answer, saved], has_more: false }); });
      expect(visibleMessages.map((m) => m.id)).toEqual([uuid(1), uuid(2), "local-9", "streaming"]);
      expect(routeState.chatLoading).toBe(false);
      expect(peekCachedChatPage("chat-a")).toBeNull();
      // Its reply is done: the chat is read again, and the turn shows once, as saved.
      const reply = message(uuid(4), "Reply");
      (api.listMessages as jest.Mock).mockResolvedValueOnce({ messages: [hello, answer, saved, reply], has_more: false });
      await act(async () => {
        setThread((prev) => [...prev.filter((m) => m.id !== "streaming"), reply]);
        view.rerender(<RouteProbe routeId="chat-a" />);
      });
      await settle();
      expect(api.listMessages).toHaveBeenCalledTimes(2);
      expect(visibleMessages.map((m) => m.id)).toEqual([uuid(1), uuid(2), uuid(3), uuid(4)]);
      expect(peekCachedChatPage("chat-a")?.messages.map((m) => m.id)).toEqual([uuid(1), uuid(2), uuid(3), uuid(4)]);
    } finally {
      jest.useRealTimers();
    }
  });

  it("replaces the cancelled recovery read when the access token rotates", async () => {
    jest.useFakeTimers();
    try {
      const page = deferred<Page>();
      const first = deferred<Page>();
      const view = await sendPastTheCap(page.promise);
      await act(async () => { page.resolve({ messages: [hello, answer], has_more: false }); });
      const reply = message(uuid(4), "Recovered");
      (api.listMessages as jest.Mock).mockReturnValueOnce(first.promise)
        .mockResolvedValueOnce({ messages: [hello, answer, reply], has_more: false });
      await act(async () => {
        setThread([hello, answer]);
        view.rerender(<RouteProbe routeId="chat-a" />);
      });
      await settle();
      expect(api.listMessages).toHaveBeenCalledTimes(2);
      await view.rerender(<RouteProbe routeId="chat-a" token="refreshed" />);
      await settle();
      await act(async () => { first.resolve({ messages: [hello, answer], has_more: false }); });
      expect(visibleMessages.at(-1)?.id).toBe(reply.id);
      expect(api.listMessages).toHaveBeenCalledTimes(3);
    } finally {
      jest.useRealTimers();
    }
  });

  it("merges the late page once the turn that went first was refused (busy) before it landed", async () => {
    jest.useFakeTimers();
    try {
      const page = deferred<Page>();
      const view = await sendPastTheCap(page.promise);
      // The reply the chat was left on still streams: the turn is refused, its bubble and dots go, Retry shows.
      await act(async () => {
        setThread((prev) => prev.filter((m) => m.id !== "local-9" && m.id !== "streaming"));
        view.rerender(<RouteProbe routeId="chat-a" />);
      });
      // The page that lands next holds the user's own last exchange, which the cache lacked.
      const lastExchange = [userRow(uuid(3), "Asked before leaving"), message(uuid(4), "The long reply")];
      await act(async () => { page.resolve({ messages: [hello, answer, ...lastExchange], has_more: false }); });
      expect(visibleMessages.map((m) => m.id)).toEqual([uuid(1), uuid(2), uuid(3), uuid(4)]);
      await settle();
      expect(api.listMessages).toHaveBeenCalledTimes(1);
      expect(isCachedChatPageFresh("chat-a", undefined)).toBe(true);
    } finally {
      jest.useRealTimers();
    }
  });

  it("reads the chat again when follow-up questions change the thread while that read is out", async () => {
    jest.useFakeTimers();
    try {
      const page = deferred<Page>();
      const view = await sendPastTheCap(page.promise);
      const saved = userRow(uuid(3), "Next question");
      await act(async () => { page.resolve({ messages: [hello, answer, saved], has_more: false }); });
      const reply = message(uuid(4), "Reply");
      const firstRead = deferred<Page>();
      (api.listMessages as jest.Mock).mockReturnValueOnce(firstRead.promise);
      await act(async () => {
        setThread((prev) => [...prev.filter((m) => m.id !== "streaming"), reply]);
        view.rerender(<RouteProbe routeId="chat-a" />);
      });
      await settle();
      expect(api.listMessages).toHaveBeenCalledTimes(2);
      const withPrompts = { ...reply, related_prompts: ["More?"] };
      (api.listMessages as jest.Mock).mockResolvedValueOnce({ messages: [hello, answer, saved, withPrompts], has_more: false });
      await act(async () => { setThread((prev) => prev.map((m) => (m.id === reply.id ? withPrompts : m))); });
      await settle();
      // The read the questions landed under is dropped; the one after it holds them.
      await act(async () => { firstRead.resolve({ messages: [hello, answer, saved, reply], has_more: false }); });
      await settle();
      expect(api.listMessages).toHaveBeenCalledTimes(3);
      expect(visibleMessages.map((m) => m.id)).toEqual([uuid(1), uuid(2), uuid(3), uuid(4)]);
      expect(visibleMessages[3].related_prompts).toEqual(["More?"]);
      expect(peekCachedChatPage("chat-a")?.messages[3].related_prompts).toEqual(["More?"]);
    } finally {
      jest.useRealTimers();
    }
  });

  it("merges the page as usual after Stop took back the turn waiting for it", async () => {
    jest.useFakeTimers();
    try {
      const page = deferred<Page>();
      (api.listMessages as jest.Mock).mockReturnValueOnce(page.promise);
      const view = await render(<RouteProbe routeId="chat-a" />);
      const turn = heldTurn();
      let verdict: boolean | undefined;
      await act(async () => {
        setThread((prev) => [...prev, sent, streamingRow]);
        view.rerender(<RouteProbe routeId="chat-a" streaming />);
        void whenOpenedPageSettled("chat-a", turn).then((go) => { verdict = go; });
      });
      // Stop (useChat.stopGeneration): the turn stops waiting, and its bubble and dots go.
      await act(async () => {
        withdrawFromOpenedPage("chat-a", turn);
        setThread((prev) => prev.filter((m) => m.id !== "local-9" && m.id !== "streaming"));
        view.rerender(<RouteProbe routeId="chat-a" />);
      });
      expect(verdict).toBe(false);
      await act(async () => { await jest.advanceTimersByTimeAsync(OPENED_PAGE_WAIT_MS); });
      const elsewhere = [userRow(uuid(3), "From the laptop"), message(uuid(4), "Laptop answer")];
      await act(async () => { page.resolve({ messages: [hello, answer, ...elsewhere], has_more: false }); });
      expect(visibleMessages.map((m) => m.id)).toEqual([uuid(1), uuid(2), uuid(3), uuid(4)]);
      expect(api.listMessages).toHaveBeenCalledTimes(1);
      expect(mockComposer.stashFailedDraftForThread).not.toHaveBeenCalled();
    } finally {
      jest.useRealTimers();
    }
  });

  it("forgets the last open's server read when the chat opens again", async () => {
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    await view.rerender(<RouteProbe routeId={undefined as unknown as string} />);
    const later = Date.now() + 21_000;
    const clock = jest.spyOn(Date, "now").mockReturnValue(later);
    try {
      (api.listMessages as jest.Mock).mockReturnValue(deferred<Page>().promise);
      await view.rerender(<RouteProbe routeId="chat-a" />);
      expect(visibleMessages).toEqual([hello, answer]);
      // A thumbs-up while the read is out: nothing this open read backs the thread yet.
      await act(async () => {
        setThread((prev) => prev.map((m) => (m.id === answer.id ? { ...m, feedback: "up" } : m)));
      });
      expect(isCachedChatPageFresh("chat-a", undefined)).toBe(false);
    } finally {
      clock.mockRestore();
    }
  });

  it("reopens a chat it showed moments ago without reading it again", async () => {
    const view = await openAThenB();
    await view.rerender(<RouteProbe routeId="chat-a" />);
    expect(visibleMessages).toEqual([hello, answer]);
    expect(routeState.chatLoading).toBe(false);
    expect(routeState.chatTitle).toBe("chat-a");
    expect(api.listMessages).not.toHaveBeenCalled();
    expect(readCachedChatMessages).not.toHaveBeenCalled();
  });

  it("reads the chat again when its drawer row changed since", async () => {
    const view = await openAThenB();
    (getCachedChat as jest.Mock).mockImplementation((id: string) =>
      listedChat(id, id === "chat-a" ? "2026-01-02T00:00:00Z" : undefined));
    await view.rerender(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(api.listMessages).toHaveBeenCalledWith("token", "chat-a", { limit: 40, signal: expect.any(AbortSignal) }));
  });

  it("reads the chat again after the app was in the background", async () => {
    const view = await openAThenB();
    await act(async () => { for (const handler of [...appStateHandlers]) handler("background"); });
    (api.listMessages as jest.Mock).mockReturnValue(deferred<Page>().promise);
    await view.rerender(<RouteProbe routeId="chat-a" />);
    // Painted from memory at once, and read again.
    expect(visibleMessages).toEqual([hello, answer]);
    expect(routeState.historyPending).toBe(false);
    expect(api.listMessages).toHaveBeenCalledWith("token", "chat-a", { limit: 40, signal: expect.any(AbortSignal) });
    expect(readCachedChatMessages).not.toHaveBeenCalled();
  });

  it("listens to the app's state once while a reply streams in, not again for each message", async () => {
    const subscribe = jest.spyOn(foregroundRefresh, "onAppStateChange");
    try {
      const view = await render(<RouteProbe routeId="chat-a" />);
      await waitFor(() => expect(routeState.chatLoading).toBe(false));
      const listening = subscribe.mock.calls.length;
      await act(async () => {
        setThread((prev) => [...prev, sent, streamingRow]);
        view.rerender(<RouteProbe routeId="chat-a" streaming />);
      });
      for (const word of ["Once", "Once upon", "Once upon a time"]) {
        await act(async () => {
          setThread((prev) => [...prev.filter((m) => m.id !== "streaming"), { ...streamingRow, content: word }]);
        });
        await act(async () => {
          setThread((prev) => [...prev, message(`tail-${word}`, word)]);
        });
      }
      expect(subscribe.mock.calls.length).toBe(listening);
      // The one listener still reads the chat on a return.
      await act(async () => { for (const handler of [...appStateHandlers]) handler("background"); });
      (api.listMessages as jest.Mock).mockClear();
      await view.rerender(<RouteProbe routeId="chat-a" />);
      await act(async () => { for (const handler of [...appStateHandlers]) handler("active"); });
      await waitFor(() => expect(api.listMessages).toHaveBeenCalledWith("token", "chat-a", { limit: 40, signal: expect.any(AbortSignal) }));
    } finally {
      subscribe.mockRestore();
    }
  });

  it("keeps an older window when a foreground reply lands in the same React commit", async () => {
    const rows = Array.from({ length: 320 }, (_, i) => message(uuid(100 + i), "Row"));
    const older = Array.from({ length: 40 }, (_, i) => message(uuid(60 + i), "Earlier"));
    (api.listMessages as jest.Mock).mockResolvedValueOnce({ messages: rows, has_more: true });
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    const refresh = deferred<Page>();
    const page = deferred<Page>();
    (api.listMessages as jest.Mock).mockClear().mockReturnValueOnce(refresh.promise).mockReturnValueOnce(page.promise);
    const now = Date.now();
    const clock = jest.spyOn(Date, "now").mockReturnValue(now);
    try {
      await act(async () => { for (const handler of [...appStateHandlers]) handler("background"); });
      clock.mockReturnValue(now + 10 * 60_000);
      await view.rerender(<RouteProbe routeId="chat-a" />);
      await act(async () => { for (const handler of [...appStateHandlers]) handler("active"); });
    } finally {
      clock.mockRestore();
    }
    await waitFor(() => expect(api.listMessages).toHaveBeenCalledTimes(1));
    await act(async () => {
      const loading = routeState.loadOlderMessages();
      page.resolve({ messages: older, has_more: true });
      await loading;
      refresh.resolve({ messages: rows.slice(-40), has_more: true });
    });
    expect(visibleMessages[0]?.id).toBe(uuid(60));
    expect(visibleMessages.at(-1)?.id).toBe(uuid(379));
  });

  // Pre-launch review 2026-11-27: a chat deleted on another device stayed on screen after a
  // return to the app, its failed read reported and the thread left as it was.
  it("takes the open chat away when the read on a return finds it deleted elsewhere", async () => {
    const deleted: string[] = [];
    const stop = onAppEvent("chatsDeleted", ({ chatIds }) => void deleted.push(...chatIds));
    const now = Date.now();
    const clock = jest.spyOn(Date, "now").mockReturnValue(now);
    try {
      const view = await render(<RouteProbe routeId="chat-a" />);
      await waitFor(() => expect(routeState.chatLoading).toBe(false));
      await act(async () => { for (const handler of [...appStateHandlers]) handler("background"); });
      (api.listMessages as jest.Mock).mockRejectedValue(new ApiRequestError(404, "Gone"));
      // Away past the page's stale window.
      clock.mockReturnValue(now + 10 * 60_000);
      await view.rerender(<RouteProbe routeId="chat-a" />);
      await act(async () => { for (const handler of [...appStateHandlers]) handler("active"); });
      await waitFor(() => expect(deleted).toEqual(["chat-a"]));
      expect(abandonActiveChatIfDeleted).toHaveBeenCalledWith(["chat-a"]);
    } finally {
      stop();
      clock.mockRestore();
    }
  });

  // Review of #3190: a 404 that came back after the thread changed (a feedback tap) was dropped
  // with the stale page, and the deleted chat stayed on screen.
  it("takes the open chat away when a read finds it deleted even after its thread changed", async () => {
    const deleted: string[] = [];
    const stop = onAppEvent("chatsDeleted", ({ chatIds }) => void deleted.push(...chatIds));
    const now = Date.now();
    const clock = jest.spyOn(Date, "now").mockReturnValue(now);
    try {
      const view = await render(<RouteProbe routeId="chat-a" />);
      await waitFor(() => expect(routeState.chatLoading).toBe(false));
      await act(async () => { for (const handler of [...appStateHandlers]) handler("background"); });
      const page = deferred<Page>();
      (api.listMessages as jest.Mock).mockClear().mockReturnValue(page.promise);
      clock.mockReturnValue(now + 10 * 60_000);
      await view.rerender(<RouteProbe routeId="chat-a" />);
      await act(async () => { for (const handler of [...appStateHandlers]) handler("active"); });
      await waitFor(() => expect(api.listMessages).toHaveBeenCalled());
      await act(async () => { setThread((rows) => rows.map((row) => ({ ...row }))); });
      await act(async () => { page.reject(new ApiRequestError(404, "Gone")); });
      await waitFor(() => expect(deleted).toEqual(["chat-a"]));
    } finally {
      stop();
      clock.mockRestore();
    }
  });

  it("keeps the thread once a turn finishes, so the next open paints it", async () => {
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    expect(isCachedChatPageFresh("chat-a", undefined)).toBe(true);
    await act(async () => {
      setThread((prev) => [...prev, sent, streamingRow]);
      view.rerender(<RouteProbe routeId="chat-a" streaming />);
    });
    expect(isCachedChatPageFresh("chat-a", undefined)).toBe(false);
    const reply = message(uuid(4), "Reply");
    await act(async () => {
      setThread((prev) => [...prev.filter((m) => m.id !== "streaming"), reply]);
      view.rerender(<RouteProbe routeId="chat-a" />);
    });
    expect(peekCachedChatPage("chat-a")?.messages.map((m) => m.id)).toEqual([uuid(1), uuid(2), "local-9", uuid(4)]);
    expect(isCachedChatPageFresh("chat-a", undefined)).toBe(true);
  });

  it("does not redraw the rows the network page left as they were", async () => {
    const page = deferred<Page>();
    (api.listMessages as jest.Mock).mockReturnValue(page.promise);
    renders.clear();
    await render(<ListProbe routeId="chat-a" />);
    expect(Object.fromEntries(renders)).toEqual({ [uuid(1)]: 1, [uuid(2)]: 1 });
    await act(async () => {
      page.resolve({ messages: [{ ...hello }, { ...answer, content: "Hi there, edited" }], has_more: false });
    });
    expect(Object.fromEntries(renders)).toEqual({ [uuid(1)]: 1, [uuid(2)]: 2 });
  });
});
