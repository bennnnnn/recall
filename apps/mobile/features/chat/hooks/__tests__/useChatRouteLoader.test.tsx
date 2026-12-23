import { reportDisconnected, reportReconnected } from "@/lib/network/reconnectRefresh";
import React, { memo, useLayoutEffect, useState } from "react";
import { useChatViewVersion } from "@/features/chat/hooks/useChatViewVersion";
import { AppState, Text } from "react-native";
import { act, render, waitFor } from "@testing-library/react-native";

import { useChatMetadata, type ChatMetadata } from "@/features/chat/hooks/useChatMetadata";
import { beforeChatSend } from "@/features/chat/model/beforeChatSend";
import { useChatRouteLoader } from "@/features/chat/hooks/useChatRouteLoader";
import { api, type Message } from "@/lib/api";
import * as sentry from "@/lib/sentry";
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
import { OPENED_PAGE_WAIT_MS, releaseConnectedSend, whenOpenedPageSettled, withdrawFromOpenedPage } from "@/features/chat/model/openedPage";
import {
  resetComposerAttachmentQueueForTest,
  takeQueuedComposerAttachment,
} from "@/features/attachments/model/pendingComposerAttachment";
import type { PendingAttachment } from "@/features/attachments/model/attachments";
import type { PendingSend } from "@/features/chat/model/sendLogic";
import { ApiRequestError } from "@/lib/api/client";


let mockSession = 0;
let mockFetchedAlone = false;
let mockRevision = 0;
let mockChatChange: ((id: string, patch: Record<string, unknown> | null) => void) | undefined;
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => mockSession }));
jest.mock("@/features/chat/drawer/drawer", () => ({
  registerChatHighlightClearer: () => () => {},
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
  // `mockFetchedAlone` leaves the row unfetched this session, though the drawer lists it.
  return {
    getCachedChat, getFetchedChat: (id: string) => mockFetchedAlone ? undefined : getCachedChat(id),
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

const probeRouter = { setParams: jest.fn() };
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
const routeScroll = jest.fn();
const routeList = { current: { scrollToIndex: routeScroll } as unknown as import("@shopify/flash-list").FlashListRef<Message> };
function useRouteProbe(routeId: string, token: string, streaming: boolean, highlight?: string) {
  const [chatId, updateChatId] = useState<string | null>(null);
  const [messages, updateMessages] = useState<Message[]>([]);
  const metadata = useChatMetadata(chatId);
  const chatView = useChatViewVersion(routeId);
  const result = useChatRouteLoader({
    view: chatView,
    token, routeChatId: routeId, routeHighlightMessage: highlight,
    router: probeRouter as never,
    draft: routeDraft as never,
    chatId, setChatId: updateChatId, messages, editThread: updateMessages,
    streaming, stopGeneration: jest.fn(), listRef: routeList, metadata, title,
    showActionBanner: banner, t: translate,
  });
  useLayoutEffect(() => { routeState = { ...result, ...metadata }; visibleMessages = messages; });
  useLayoutEffect(() => { setThread = updateMessages; }, [updateMessages]);
  return { result, messages };
}
function RouteProbe({ routeId, highlight, token = "token", streaming = false }: {
  highlight?: string;
  routeId: string;
  token?: string;
  streaming?: boolean;
}) {
  const { result } = useRouteProbe(routeId, token, streaming, highlight);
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

  it("shows server history before disk or details and ignores the late file", async () => {
    const disk = deferred<{ messages: Message[]; has_more: boolean }>();
    const details = deferred<unknown>();
    (readCachedChatMessages as jest.Mock).mockReturnValueOnce(disk.promise);
    (api.getChat as jest.Mock).mockReturnValueOnce(details.promise);
    await render(<RouteProbe routeId="chat-a" />);
    expect(visibleMessages).toEqual([current]);
    expect(routeState.chatLoading).toBe(false);
    await act(async () => {
      disk.resolve({ messages: [message("old", "Old")], has_more: false });
      details.resolve({ id: "chat-a", title: "Arrived later" });
    });
    expect(visibleMessages).toEqual([current]);
    expect(routeState.chatTitle).toBe("Arrived later");
  });

  it("keeps authorized messages on a details failure", async () => {
    (api.getChat as jest.Mock).mockRejectedValueOnce(new Error("slow metadata"));
    await render(<RouteProbe routeId="chat-a" />);
    expect(visibleMessages).toEqual([current]);
    expect(banner).not.toHaveBeenCalled();
  });

  it("does not let late details delete a different chat", async () => {
    const old = deferred<unknown>();
    (api.getChat as jest.Mock).mockReturnValueOnce(old.promise);
    const view = await render(<RouteProbe routeId="chat-a" />);
    await view.rerender(<RouteProbe routeId="chat-b" />);
    await act(async () => old.reject(new ApiRequestError(404, "Gone")));
    expect(routeState.chatTitle).toBe("chat-b");
    expect(visibleMessages).toEqual([current]);
  });

  it("falls back to the newest page for a replaced Library anchor", async () => {
    const error = new ApiRequestError(422, JSON.stringify({ detail: { code: "invalid_cursor" } }));
    (api.listMessages as jest.Mock).mockRejectedValueOnce(error)
      .mockResolvedValueOnce({ messages: [current], has_more: true });
    await render(<RouteProbe routeId="chat-a" highlight={uuid(60)} />);
    expect(probeRouter.setParams).toHaveBeenCalledWith({ highlightMessage: undefined });
    expect(routeState.highlightedMessageId).toBeNull();
    expect(api.listMessages).toHaveBeenCalledTimes(2);
    expect(api.listMessages).toHaveBeenLastCalledWith("token", "chat-a", { limit: 40, signal: expect.any(AbortSignal) });
    expect(visibleMessages).toEqual([current]);
    expect(routeState.newerPage).toBeNull();
  });

  // Library's "Open in chat" for a row another device added, back on this chat loaded whole: the
  // route stays, nothing was left to page, and the hit was never read (review of #3163).
  it("reads the window of a same-chat Library hit the whole loaded chat lacks", async () => {
    (api.listMessages as jest.Mock).mockResolvedValueOnce({ messages: [current], has_more: false });
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    const hit = message(uuid(80), "From the laptop");
    (api.listMessages as jest.Mock).mockResolvedValueOnce({ messages: [current, hit], has_more: false, has_more_after: false });
    await view.rerender(<RouteProbe routeId="chat-a" highlight={hit.id} />);
    await waitFor(() => expect(visibleMessages).toEqual([current, hit]));
    expect(api.listMessages).toHaveBeenLastCalledWith("token", "chat-a", expect.objectContaining({ around: hit.id }));
    expect(routeState.highlightedMessageId).toBe(hit.id);
  });

  // Review of #3163: a Library open whose read fails (not a replaced anchor) shows the chat's saved page.
  it("shows the saved page when a Library hit's read fails", async () => {
    const saved = [message(uuid(70), "Saved earlier")];
    (readCachedChatMessages as jest.Mock).mockResolvedValue({ messages: saved, has_more: false, cached_at: "2026-01-01T00:00:00Z" });
    (api.listMessages as jest.Mock).mockRejectedValueOnce(new Error("server down"));
    await render(<RouteProbe routeId="chat-a" highlight={uuid(60)} />);
    await waitFor(() => expect(visibleMessages).toEqual(saved));
    expect(api.listMessages).toHaveBeenCalledTimes(1);
    expect(routeState.chatLoading).toBe(false);
    expect(routeState.highlightedMessageId).toBeNull();
  });

  // With no saved page to fall back on, the request stayed set with nothing to scroll to, and the
  // plans offer waited on it for good (review of #3163).
  it("ends a Library hit's request when its read fails and nothing is saved", async () => {
    (readCachedChatMessages as jest.Mock).mockResolvedValue(null);
    const page = deferred<Page>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(page.promise);
    await render(<RouteProbe routeId="chat-a" highlight={uuid(60)} />);
    await act(async () => {});
    // Kept while the window is read over the empty thread.
    expect(routeState.highlightedMessageId).toBe(uuid(60));
    await act(async () => page.reject(new Error("server down")));
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    expect(visibleMessages).toEqual([]);
    expect(routeState.highlightedMessageId).toBeNull();
  });

  // Review of #3163: a Library hit on a chat this session fetched no row for opened under a blank
  // header until its details landed, and for good when they failed.
  it("titles a Library hit from the drawer's row at once", async () => {
    mockFetchedAlone = true;
    try {
      (getCachedChat as jest.Mock).mockReturnValue(listedChat("chat-a"));
      (api.getChat as jest.Mock).mockRejectedValue(new Error("server down"));
      (api.listMessages as jest.Mock).mockReturnValueOnce(deferred<Page>().promise);
      await render(<RouteProbe routeId="chat-a" highlight={uuid(60)} />);
      await act(async () => {});
      expect(routeState.chatTitle).toBe("chat-a");
    } finally {
      mockFetchedAlone = false;
    }
  });

  // A Library hit on a chat whose reply still streams: the window's read waits out the stream, and
  // the thread stood empty meanwhile though this device held the hit (review of #3163).
  it("paints this device's copy of a Library hit while its window is read", async () => {
    const hit = message(uuid(60), "Library");
    (readCachedChatMessages as jest.Mock).mockResolvedValue({
      messages: [message(uuid(59), "Before"), hit], has_more: true, cached_at: new Date().toISOString(),
    });
    const page = deferred<Page>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(page.promise);
    await render(<RouteProbe routeId="chat-a" highlight={hit.id} />);
    await act(async () => {});
    expect(visibleMessages.map((row) => row.content)).toEqual(["Before", "Library"]);
    await act(async () => page.resolve({ messages: [hit, message(uuid(61), "After")], has_more: true }));
    expect(visibleMessages.map((row) => row.content)).toEqual(["Library", "After"]);
  });

  it("never paints this device's copy over a window that landed first", async () => {
    const hit = message(uuid(60), "Library");
    const disk = deferred<unknown>();
    (readCachedChatMessages as jest.Mock).mockReturnValueOnce(disk.promise);
    (api.listMessages as jest.Mock).mockResolvedValueOnce({ messages: [hit, message(uuid(61), "After")], has_more: true });
    await render(<RouteProbe routeId="chat-a" highlight={hit.id} />);
    await act(async () => disk.resolve({ messages: [message(uuid(59), "Before"), hit], has_more: true }));
    expect(visibleMessages.map((row) => row.content)).toEqual(["Library", "After"]);
  });

  it("paints no copy of the chat that lacks the Library hit", async () => {
    (readCachedChatMessages as jest.Mock).mockResolvedValue({
      messages: [message(uuid(59), "Tail")], has_more: true, cached_at: new Date().toISOString(),
    });
    (api.listMessages as jest.Mock).mockReturnValueOnce(deferred<Page>().promise);
    await render(<RouteProbe routeId="chat-a" highlight={uuid(60)} />);
    await act(async () => {});
    expect(visibleMessages).toEqual([]);
  });

  // The fallback after a failed window read painted the row read before a rename made while it was
  // out, so the old title came back (review of #3163).
  it("keeps a rename made while a failed Library read was out", async () => {
    const hit = message(uuid(60), "Library");
    (readCachedChatMessages as jest.Mock).mockResolvedValue({
      messages: [hit], has_more: false, cached_at: new Date().toISOString(),
    });
    // Not fetched this session: the details are read, before the rename.
    mockFetchedAlone = true;
    try {
      (getCachedChat as jest.Mock).mockReturnValue(listedChat("chat-a"));
      const page = deferred<Page>();
      (api.listMessages as jest.Mock).mockReturnValueOnce(page.promise);
      await render(<RouteProbe routeId="chat-a" highlight={hit.id} />);
      await act(async () => {});
      mockRevision += 1;
      (getCachedChat as jest.Mock).mockReturnValue({ ...listedChat("chat-a"), title: "Renamed" });
      await act(async () => page.reject(new Error("server down")));
      expect(routeState.chatTitle).toBe("Renamed");
    } finally {
      mockFetchedAlone = false;
    }
  });

  it("clears the previous thread while a Library destination is still loading", async () => {
    const view = await render(<RouteProbe routeId="chat-a" />);
    expect(visibleMessages).toEqual([current]);
    const page = deferred<{ messages: Message[]; has_more: boolean }>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(page.promise);
    await view.rerender(<RouteProbe routeId="chat-b" highlight={uuid(60)} />);
    expect(visibleMessages).toEqual([]);
    expect(routeState.chatTitle).not.toBe("chat-a");
    expect(routeState.historyPending).toBe(true);
    await act(async () => page.resolve({ messages: [message(uuid(60), "Library")], has_more: false }));
    expect(visibleMessages.map((row) => row.content)).toEqual(["Library"]);
  });

  it("opens directly around a Library hit with newer history below it", async () => {
    jest.useFakeTimers();
    try {
      const rows = [message(uuid(9), "Before"), current, message(uuid(11), "After")];
      (api.listMessages as jest.Mock).mockResolvedValueOnce({ messages: rows, has_more: true, has_more_after: true });
      await render(<RouteProbe routeId="chat-a" highlight={current.id} />);
      expect(api.listMessages).toHaveBeenCalledTimes(1);
      expect(api.listMessages).toHaveBeenCalledWith("token", "chat-a", expect.objectContaining({ around: current.id }));
      expect(routeState.newerPage).not.toBeNull();
      expect(visibleMessages).toEqual(rows);
      expect(keepCachedChatPage).not.toHaveBeenCalled();
      await act(async () => { await jest.advanceTimersByTimeAsync(32); });
      expect(routeScroll).toHaveBeenCalledWith({ index: 1, animated: true, viewPosition: 0.5 });
      expect(routeState.highlightedMessageId).toBe(current.id);
      await act(async () => { await jest.advanceTimersByTimeAsync(3500); });
      expect(routeState.highlightedMessageId).toBeNull();
    } finally {
      jest.useRealTimers();
    }
  });

  // A Library hit chosen while an older page was still being read: the read refused the hit's
  // window, and the request ended without it (review of #3163).
  it("reads a Library hit's window over an older page still being read", async () => {
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    const older = deferred<{ messages: Message[]; has_more: boolean }>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(older.promise);
    let loading!: Promise<void>;
    await act(async () => { loading = routeState.loadOlderMessages(); });
    const hit = message(uuid(90), "Far back");
    const window = [message(uuid(89), "Before"), hit];
    (api.listMessages as jest.Mock).mockResolvedValueOnce({ messages: window, has_more: true, has_more_after: true });
    await view.rerender(<RouteProbe routeId="chat-a" highlight={hit.id} />);
    await waitFor(() => expect(visibleMessages).toEqual(window));
    expect(api.listMessages).toHaveBeenLastCalledWith("token", "chat-a", expect.objectContaining({ around: hit.id }));
    expect(routeState.highlightedMessageId).toBe(hit.id);
    // The older page lands after: it belongs to a request the window replaced.
    await act(async () => {
      older.resolve({ messages: [message("old-a", "A older")], has_more: true });
      await loading;
    });
    expect(visibleMessages).toEqual(window);
  });

  it("keeps a newer local selection when the original opening window lands late", async () => {
    const first = message(uuid(60), "First");
    const second = message(uuid(61), "Second");
    (readCachedChatMessages as jest.Mock).mockResolvedValue({
      messages: [first, second], has_more: true, cached_at: new Date().toISOString(),
    });
    const page = deferred<Page>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(page.promise);
    const view = await render(<RouteProbe routeId="chat-a" highlight={first.id} />);
    await waitFor(() => expect(visibleMessages).toEqual([first, second]));
    await view.rerender(<RouteProbe routeId="chat-a" highlight={second.id} />);
    await act(async () => page.resolve({ messages: [first], has_more: true }));
    expect(routeState.chatLoading).toBe(false);
    expect(visibleMessages).toEqual([first, second]);
  });

  it("reads a same-chat Library hit after an empty failed open", async () => {
    (api.listMessages as jest.Mock).mockRejectedValueOnce(new Error("offline"));
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    expect(visibleMessages).toEqual([]);
    const hit = message(uuid(61), "Recovered");
    (api.listMessages as jest.Mock).mockResolvedValueOnce({ messages: [hit], has_more: true });
    await view.rerender(<RouteProbe routeId="chat-a" highlight={hit.id} />);
    await waitFor(() => expect(visibleMessages).toEqual([hit]));
  });

  it("preserves a send admitted after a pending Library window on the live page", async () => {
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    const around = deferred<Page>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(around.promise);
    const other = message(uuid(91), "Far back");
    await view.rerender(<RouteProbe routeId="chat-a" highlight={other.id} />);
    await waitFor(() => expect(api.listMessages).toHaveBeenLastCalledWith("token", "chat-a", expect.objectContaining({ around: other.id })));
    const sent = message("local-sent", "Sending now");
    await act(async () => {
      const admitted = await beforeChatSend(routeState, jest.fn())();
      expect(admitted).toBe(true);
      setThread((rows) => [...rows, sent]);
    });
    await act(async () => around.resolve({ messages: [other], has_more: true }));
    expect(visibleMessages).toEqual([current, sent]);
  });

  it("cancels a waiting Send jump for a Library selection already on screen", async () => {
    const hit = message(uuid(91), "First");
    const local = message(uuid(92), "Second");
    (api.listMessages as jest.Mock).mockResolvedValueOnce({ messages: [hit, local], has_more: true, has_more_after: true });
    const view = await render(<RouteProbe routeId="chat-a" highlight={hit.id} />);
    await waitFor(() => expect(routeState.newerPage).not.toBeNull());
    const latest = deferred<Page>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(latest.promise);
    const scroll = jest.fn();
    let admitted!: Promise<boolean>;
    await act(async () => { admitted = beforeChatSend(routeState, scroll)(); });
    await view.rerender(<RouteProbe routeId="chat-a" highlight={local.id} />);
    await act(async () => latest.resolve({ messages: [current], has_more: true }));
    await expect(admitted).resolves.toBe(false);
    expect(scroll).not.toHaveBeenCalled();
    expect(visibleMessages).toEqual([hit, local]);
  });

  it("keeps a cached Library hit selected after a normal open while the newest page is outstanding", async () => {
    const hit = message(uuid(60), "Library");
    (readCachedChatMessages as jest.Mock).mockResolvedValue({
      messages: [hit], has_more: true, cached_at: new Date().toISOString(),
    });
    const page = deferred<Page>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(page.promise);
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(visibleMessages).toEqual([hit]));
    await view.rerender(<RouteProbe routeId="chat-a" highlight={hit.id} />);
    await act(async () => page.resolve({ messages: [message(uuid(120), "Latest")], has_more: true }));
    expect(visibleMessages).toEqual([hit]);
    expect(routeState.chatLoading).toBe(false);
  });

  it("keeps a loaded Library hit when an older window lands late", async () => {
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    const around = deferred<{ messages: Message[]; has_more: boolean }>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(around.promise);
    const other = message(uuid(91), "Far back");
    await view.rerender(<RouteProbe routeId="chat-a" highlight={other.id} />);
    await waitFor(() => expect(api.listMessages).toHaveBeenLastCalledWith("token", "chat-a", expect.objectContaining({ around: other.id })));
    await view.rerender(<RouteProbe routeId="chat-a" highlight={current.id} />);
    await act(async () => around.resolve({ messages: [other], has_more: true }));
    expect(visibleMessages).toEqual([current]);
  });

  it("reads a Library hit's window over a jump to the newest page still under way", async () => {
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    const latest = deferred<{ messages: Message[]; has_more: boolean }>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(latest.promise);
    let jumping!: Promise<boolean>;
    const scroll = jest.fn();
    const send = jest.fn();
    const before = beforeChatSend({ ...routeState, newerPage: { loading: false } }, scroll);
    await act(async () => {
      jumping = before().then((allowed) => {
        if (allowed) send();
        return allowed;
      });
    });
    const hit = message(uuid(91), "Far back");
    const window = [message(uuid(88), "Before"), hit];
    const around = deferred<{ messages: Message[]; has_more: boolean; has_more_after: boolean }>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(around.promise);
    await view.rerender(<RouteProbe routeId="chat-a" highlight={hit.id} />);
    await waitFor(() => expect(api.listMessages).toHaveBeenLastCalledWith("token", "chat-a", expect.objectContaining({ around: hit.id })));
    // The jump the window replaced lands first: nothing of it shows.
    await act(async () => {
      latest.resolve({ messages: [current, message(uuid(92), "Newest")], has_more: false });
      expect(await jumping).toBe(false);
      expect(send).not.toHaveBeenCalled();
      expect(scroll).not.toHaveBeenCalled();
    });
    expect(visibleMessages).toEqual([current]);
    await act(async () => around.resolve({ messages: window, has_more: true, has_more_after: true }));
    expect(visibleMessages).toEqual(window);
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

  // Review of #3163: the details and the page are read apart; one open the API refused sent
  // two chat_load reports where the old joined read sent one.
  it("reports a failed open once", async () => {
    const reported = jest.spyOn(sentry, "reportFailure").mockImplementation(() => {});
    (api.getChat as jest.Mock).mockRejectedValue(new ApiRequestError(503, "Unavailable"));
    (api.listMessages as jest.Mock).mockRejectedValue(new ApiRequestError(503, "Unavailable"));
    await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    await act(async () => {});
    expect(reported.mock.calls.filter(([kind]) => kind === "chat_load")).toHaveLength(1);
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
type Page = { messages: Message[]; has_more: boolean; has_more_after?: boolean };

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
  it("keeps the newer foreground title when opening metadata lands last", async () => {
    (getCachedChat as jest.Mock).mockReturnValue(undefined);
    const old = deferred<unknown>();
    (api.getChat as jest.Mock).mockReturnValueOnce(old.promise).mockResolvedValueOnce({ id: "chat-a", title: "New" });
    const view = await render(<RouteProbe routeId="chat-a" />);
    jest.useFakeTimers();
    try {
      await act(async () => {
        for (const listener of appStateHandlers) listener("background");
        await jest.advanceTimersByTimeAsync(60_000);
        for (const listener of appStateHandlers) listener("active");
        await jest.advanceTimersByTimeAsync(30_000);
      });
      expect(routeState.chatTitle).toBe("New");
      await act(async () => old.resolve({ id: "chat-a", title: "Old" }));
      expect(routeState.chatTitle).toBe("New");
    } finally {
      jest.useRealTimers();
      await view.unmount();
    }
  });

  it("keeps a loaded Library hit selected during a slow foreground read", async () => {
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    const hit = message(uuid(5), "Selected");
    await act(async () => { setThread([hit]); });
    const refresh = deferred<Page>();
    (api.listMessages as jest.Mock).mockClear().mockReturnValueOnce(refresh.promise);
    jest.useFakeTimers();
    try {
      await act(async () => {
        for (const listener of appStateHandlers) listener("background");
        await jest.advanceTimersByTimeAsync(60_000);
        for (const listener of appStateHandlers) listener("active");
        await jest.advanceTimersByTimeAsync(30_000);
      });
      expect(api.listMessages).toHaveBeenCalledTimes(1);
      await view.rerender(<RouteProbe routeId="chat-a" highlight={hit.id} />);
      await act(async () => refresh.resolve({ messages: [message(uuid(200), "Latest")], has_more: true }));
      expect(visibleMessages).toEqual([hit]);
      expect(api.listMessages).toHaveBeenCalledTimes(1);
    } finally {
      jest.useRealTimers();
      await view.unmount();
    }
  });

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

  // Review of #3163: the refresh reads the details and the page apart; one refresh the API
  // refused sent two chat_refresh reports.
  it("reports a failed refresh once", async () => {
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(routeState.chatLoading).toBe(false));
    const reported = jest.spyOn(sentry, "reportFailure").mockImplementation(() => {});
    // No list row: the refresh reads the chat's details too.
    (getCachedChat as jest.Mock).mockReturnValue(undefined);
    (api.getChat as jest.Mock).mockRejectedValue(new ApiRequestError(503, "Unavailable"));
    (api.listMessages as jest.Mock).mockClear().mockRejectedValue(new ApiRequestError(503, "Unavailable"));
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
      // One report a refresh: the details read and the page read of each fail together.
      const refreshes = (api.listMessages as jest.Mock).mock.calls.length;
      expect(refreshes).toBeGreaterThan(0);
      expect((api.getChat as jest.Mock).mock.calls.length).toBeGreaterThan(0);
      expect(reported.mock.calls.filter(([kind]) => kind === "chat_refresh")).toHaveLength(refreshes);
    } finally {
      jest.useRealTimers();
      reported.mockRestore();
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
    expect(mockComposer.stashFailedDraftForThread).toHaveBeenCalledWith("new", "Next question");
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

  // A Library hit painted from this device's copy lets Send work; the window read then failed and
  // its fallback painted the copy over the turn, so the reply streamed under no question (review of #3163).
  it.each([answer.id, uuid(4)])("reconciles an answer regenerated over stale history under %s", async (id) => {
    (api.listMessages as jest.Mock).mockRejectedValueOnce(new ApiRequestError(500, "Unavailable"));
    const view = await render(<RouteProbe routeId="chat-a" />);
    await waitFor(() => expect(visibleMessages).toEqual([hello, answer]));
    const unseen = userRow(uuid(3), "The actual question");
    const reply = message(id, "New answer");
    const saved = [hello, message(uuid(5), "First answer"), unseen, reply];
    (api.listMessages as jest.Mock).mockResolvedValueOnce({ messages: saved, has_more: false });
    await act(async () => {
      setThread([hello, streamingRow]);
      view.rerender(<RouteProbe routeId="chat-a" streaming />);
    });
    await act(async () => {
      setThread([hello, reply]);
      view.rerender(<RouteProbe routeId="chat-a" />);
    });
    await waitFor(() => expect(visibleMessages.map((row) => row.id)).toEqual(saved.map((row) => row.id)));
  });

  it.each([true, false])("reconciles a send after a failed open with a late disk result, cached %s", async (cached) => {
    const disk = deferred<Page | null>();
    (readCachedChatMessages as jest.Mock).mockReturnValueOnce(disk.promise);
    (api.listMessages as jest.Mock).mockRejectedValueOnce(new ApiRequestError(500, "Unavailable"));
    const view = await render(<RouteProbe routeId="chat-a" />);
    await act(async () => { disk.resolve(cached ? { messages: [hello, answer], has_more: false } : null); });
    expect(api.listMessages).toHaveBeenCalledTimes(1);
    expect(visibleMessages).toEqual(cached ? [hello, answer] : []);
    const saved = userRow(uuid(3), "Next question");
    const reply = message(uuid(4), "Reply");
    (api.listMessages as jest.Mock).mockResolvedValueOnce({ messages: [hello, answer, saved, reply], has_more: false });
    await act(async () => {
      setThread((prev) => [...prev, sent, streamingRow]);
      view.rerender(<RouteProbe routeId="chat-a" streaming />);
    });
    await act(async () => {
      setThread((prev) => [...prev.filter((m) => m.id !== "streaming"), reply]);
      view.rerender(<RouteProbe routeId="chat-a" />);
    });
    await waitFor(() => expect(api.listMessages).toHaveBeenCalledTimes(2));
    expect(visibleMessages.map((m) => m.id)).toEqual([uuid(1), uuid(2), uuid(3), uuid(4)]);
  });

  it.each([true, false])("reconciles a turn over a failed Library read, sent before failure %s", async (early) => {
    const page = deferred<Page>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(page.promise);
    const view = await render(<RouteProbe routeId="chat-a" highlight={answer.id} />);
    await act(async () => {});
    if (!early) await act(async () => { page.reject(new ApiRequestError(503, "Unavailable")); });
    await act(async () => {
      setThread((prev) => [...prev, sent, streamingRow]);
      view.rerender(<RouteProbe routeId="chat-a" highlight={answer.id} streaming />);
    });
    if (early) await act(async () => { page.reject(new ApiRequestError(503, "Unavailable")); });
    expect(visibleMessages.map((m) => m.id)).toEqual([uuid(1), uuid(2), "local-9", "streaming"]);
    const gap = message(uuid(5), "From another phone");
    const saved = userRow(uuid(3), "Next question");
    const reply = message(uuid(4), "Reply");
    (api.listMessages as jest.Mock).mockResolvedValueOnce({ messages: [hello, answer, gap, saved, reply], has_more: false });
    jest.useFakeTimers();
    try {
      await act(async () => {
        setThread((prev) => [...prev.filter((m) => m.id !== "streaming"), reply]);
        view.rerender(<RouteProbe routeId="chat-a" highlight={answer.id} />);
      });
      await settle();
      expect(api.listMessages).toHaveBeenCalledTimes(2);
      expect(visibleMessages.map((m) => m.id)).toEqual([uuid(1), uuid(2), uuid(5), uuid(3), uuid(4)]);
    } finally {
      jest.useRealTimers();
    }
  });

  // The window stops short of the newest row: merged, it put the turn after a gap that "load newer"
  // anchored past (review of #3163).
  it("keeps a turn sent over a Library hit after the newest row, not after a window short of it", async () => {
    const page = deferred<Page>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(page.promise);
    const view = await render(<RouteProbe routeId="chat-a" highlight={answer.id} />);
    await act(async () => {});
    await act(async () => {
      setThread((prev) => [...prev, sent, streamingRow]);
      view.rerender(<RouteProbe routeId="chat-a" highlight={answer.id} streaming />);
    });
    await act(async () => {
      page.resolve({ messages: [hello, answer, message(uuid(3), "Later")], has_more: false, has_more_after: true });
    });
    expect(visibleMessages.map((m) => m.id)).toEqual([uuid(1), uuid(2), "local-9", "streaming"]);
    expect(routeState.newerPage).toBeNull();
  });

  it("keeps the chat metadata request when a cached hit supersedes the opening window", async () => {
    (getCachedChat as jest.Mock).mockReturnValue(undefined);
    const metadata = deferred<unknown>();
    (api.getChat as jest.Mock).mockReturnValueOnce(metadata.promise);
    (api.listMessages as jest.Mock).mockReturnValueOnce(deferred<Page>().promise);
    const view = await render(<RouteProbe routeId="chat-a" highlight={answer.id} />);
    await waitFor(() => expect(visibleMessages).toContainEqual(answer));
    await view.rerender(<RouteProbe routeId="chat-a" highlight={hello.id} />);
    expect((api.getChat as jest.Mock).mock.calls[0][2].signal.aborted).toBe(false);
    await act(async () => metadata.resolve({ id: "chat-a", title: "Library", pinned: true, archived: true }));
    expect(routeState).toMatchObject({ chatTitle: "Library", pinned: true, archived: true });
  });

  it("reconciles a send begun after the opening hit changed to a cached row", async () => {
    (api.listMessages as jest.Mock).mockReturnValueOnce(deferred<Page>().promise);
    const view = await render(<RouteProbe routeId="chat-a" highlight={answer.id} />);
    await waitFor(() => expect(visibleMessages).toContainEqual(answer));
    await view.rerender(<RouteProbe routeId="chat-a" highlight={hello.id} />);
    expect(api.listMessages).toHaveBeenCalledTimes(1);
    await view.rerender(<RouteProbe routeId="chat-a" highlight={hello.id} streaming />);
    await act(async () => { setThread((rows) => [...rows, sent, streamingRow]); });
    const missed = message(uuid(40), "From another device");
    const reply = message(uuid(42), "Reply");
    (api.listMessages as jest.Mock).mockResolvedValueOnce({
      messages: [hello, answer, missed, userRow(uuid(41), "Next question"), reply], has_more: false,
    });
    await act(async () => {
      setThread((prev) => [...prev.filter((m) => m.id !== "streaming"), reply]);
      view.rerender(<RouteProbe routeId="chat-a" highlight={hello.id} />);
    });
    await waitFor(() => expect(visibleMessages).toContainEqual(missed));
    expect(api.listMessages).toHaveBeenCalledTimes(2);
  });

  it.each([true, false])("releases a held send when another hit supersedes the opening window, local=%s", async (local) => {
    const page = deferred<Page>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(page.promise);
    const view = await render(<RouteProbe routeId="chat-a" highlight={answer.id} />);
    await waitFor(() => expect(visibleMessages).toContainEqual(answer));
    const turn = heldTurn();
    const held = whenOpenedPageSettled("chat-a", turn);
    await act(async () => { setThread((rows) => [...rows, sent, streamingRow]); });
    await view.rerender(<RouteProbe routeId="chat-a" highlight={local ? hello.id : uuid(90)} streaming />);
    await expect(held).resolves.toBe(true);
    expect(turn.takenBack).toBeUndefined();
    await act(async () => page.resolve({ messages: [answer], has_more: true }));
    expect(visibleMessages.slice(-2)).toEqual([sent, streamingRow]);
    expect(api.listMessages).toHaveBeenCalledTimes(1);
    if (local) {
      const missed = message(uuid(40), "From another device");
      const reply = message(uuid(42), "Reply");
      (api.listMessages as jest.Mock).mockResolvedValueOnce({
        messages: [hello, answer, missed, userRow(uuid(41), "Next question"), reply], has_more: false,
      });
      await act(async () => {
        setThread((prev) => [...prev.filter((m) => m.id !== "streaming"), reply]);
        view.rerender(<RouteProbe routeId="chat-a" highlight={hello.id} />);
      });
      await waitFor(() => expect(visibleMessages).toContainEqual(missed));
      expect(api.listMessages).toHaveBeenCalledTimes(2);
    }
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

  /** An identified send goes on connection. Other turns still wait for the cap. */
  async function sendBeforePage(page: Promise<Page>, clientMessageId?: string) {
    (api.listMessages as jest.Mock).mockReturnValueOnce(page);
    const view = await render(<RouteProbe routeId="chat-a" />);
    const turn = { ...heldTurn(), clientMessageId };
    let verdict: boolean | undefined;
    await act(async () => {
      const local = clientMessageId ? { ...sent, client_message_id: clientMessageId } : sent;
      setThread((prev) => [...prev, local, streamingRow]);
      view.rerender(<RouteProbe routeId="chat-a" streaming />);
      void whenOpenedPageSettled("chat-a", turn).then((go) => { verdict = go; });
      releaseConnectedSend("chat-a", turn);
    });
    if (!clientMessageId) {
      expect(verdict).toBeUndefined();
      await act(async () => { await jest.advanceTimersByTimeAsync(OPENED_PAGE_WAIT_MS); });
    }
    expect(verdict).toBe(true);
    return view;
  }
  const settle = () => act(async () => { for (let i = 0; i < 10; i++) await Promise.resolve(); });

  // Review of #3163: the server answers the opening read only after the turn that went first, and
  // the chat stayed loading (no older pages, no plans sheet) for the whole reply.
  it("stops the opening read once a connected send goes before it", async () => {
    jest.useFakeTimers();
    try {
      (getCachedChat as jest.Mock).mockReturnValue(undefined);
      const page = deferred<Page>();
      await sendBeforePage(page.promise, uuid(30));
      await settle();
      expect(routeState.chatLoading).toBe(false);
      const [, , opened] = (api.listMessages as jest.Mock).mock.calls[0] as [string, string, { signal: AbortSignal }];
      expect(opened.signal.aborted).toBe(true);
    } finally {
      jest.useRealTimers();
    }
  });

  it.each([uuid(30), undefined])("reconciles an early send once after streaming, client ID %s", async (clientMessageId) => {
    jest.useFakeTimers();
    try {
      (getCachedChat as jest.Mock).mockReturnValue(undefined);
      const metadata = deferred<unknown>();
      const opening = deferred<unknown>();
      (api.getChat as jest.Mock).mockReturnValueOnce(opening.promise).mockReturnValueOnce(metadata.promise);
      const page = deferred<Page>();
      const view = await sendBeforePage(page.promise, clientMessageId);
      // The page may already hold the turn that went out: it stays unmerged while that turn is out.
      const saved = { ...userRow(uuid(3), "Next question"), client_message_id: clientMessageId };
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
      await act(async () => metadata.resolve({ id: "chat-a", title: "After send", pinned: true, archived: true }));
      await act(async () => opening.resolve({ id: "chat-a", title: "Old" }));
      expect(routeState).toMatchObject({ chatTitle: "After send", pinned: true, archived: true });
    } finally {
      jest.useRealTimers();
    }
  });

  // Review of #3163: the reconciliation's details outlive its page; leaving and reopening the chat must fence them.
  it.each([false, true])("drops a reconciliation's late details after the chat is left and reopened, gone=%s", async (gone) => {
    jest.useFakeTimers();
    try {
      (getCachedChat as jest.Mock).mockReturnValue(undefined);
      const metadata = deferred<unknown>();
      (api.getChat as jest.Mock).mockResolvedValueOnce(listedChat("chat-a")).mockReturnValueOnce(metadata.promise);
      const page = deferred<Page>();
      const view = await sendBeforePage(page.promise, uuid(30));
      const saved = { ...userRow(uuid(3), "Next question"), client_message_id: uuid(30) };
      await act(async () => { page.resolve({ messages: [hello, answer, saved], has_more: false }); });
      const reply = message(uuid(4), "Reply");
      (api.listMessages as jest.Mock).mockResolvedValueOnce({ messages: [hello, answer, saved, reply], has_more: false });
      await act(async () => {
        setThread((prev) => [...prev.filter((m) => m.id !== "streaming"), reply]);
        view.rerender(<RouteProbe routeId="chat-a" />);
      });
      await settle();
      // The reconciliation's own details read is still out.
      expect(api.getChat).toHaveBeenCalledTimes(2);
      // The drawer's list lands; chat-b opens, then chat-a again from its kept page, with no read.
      (getCachedChat as jest.Mock).mockImplementation((id: string) => listedChat(id));
      (api.listMessages as jest.Mock).mockResolvedValue({ messages: [userRow(uuid(5), "Other")], has_more: false });
      await view.rerender(<RouteProbe routeId="chat-b" />);
      await settle();
      (api.listMessages as jest.Mock).mockClear();
      await view.rerender(<RouteProbe routeId="chat-a" />);
      expect(api.listMessages).not.toHaveBeenCalled();
      expect(routeState.chatTitle).toBe("chat-a");
      await act(async () => {
        if (gone) metadata.reject(new ApiRequestError(404, "Gone"));
        else metadata.resolve({ id: "chat-a", title: "Old details", pinned: true, archived: false });
      });
      expect(routeState).toMatchObject({ chatTitle: "chat-a", pinned: false });
      expect(abandonActiveChatIfDeleted).not.toHaveBeenCalled();
      expect(visibleMessages.map((m) => m.id)).toEqual([uuid(1), uuid(2), uuid(3), uuid(4)]);
    } finally {
      jest.useRealTimers();
    }
  });

  it("replaces the cancelled recovery read when the access token rotates", async () => {
    jest.useFakeTimers();
    try {
      const page = deferred<Page>();
      const first = deferred<Page>();
      const view = await sendBeforePage(page.promise);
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
      const view = await sendBeforePage(page.promise);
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
      const view = await sendBeforePage(page.promise);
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

  it("opens a Library hit from a kept page that needs no read", async () => {
    const view = await openAThenB();
    await view.rerender(<RouteProbe routeId="chat-a" highlight={answer.id} />);
    expect(visibleMessages).toEqual([hello, answer]);
    expect(api.listMessages).not.toHaveBeenCalled();
  });

  // Review of #3163: a kept page the server must confirm painted the hit, then its newest page dropped it.
  it("reads a Library hit's own window when its kept page must be read again", async () => {
    const view = await openAThenB();
    (getCachedChat as jest.Mock).mockImplementation((id: string) =>
      listedChat(id, id === "chat-a" ? "2026-01-02T00:00:00Z" : undefined));
    const around = [userRow(uuid(7), "Before"), answer, userRow(uuid(8), "After")];
    const page = deferred<{ messages: Message[]; has_more: boolean; has_more_after: boolean }>();
    (api.listMessages as jest.Mock).mockReturnValueOnce(page.promise);
    await view.rerender(<RouteProbe routeId="chat-a" highlight={answer.id} />);
    expect(visibleMessages).toContainEqual(answer);
    await act(async () => page.resolve({ messages: around, has_more: true, has_more_after: true }));
    await waitFor(() => expect(visibleMessages).toEqual(around));
    expect(api.listMessages).toHaveBeenCalledTimes(1);
    expect(api.listMessages).toHaveBeenCalledWith("token", "chat-a", expect.objectContaining({ around: answer.id }));
    expect(routeState.newerPage).not.toBeNull();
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
