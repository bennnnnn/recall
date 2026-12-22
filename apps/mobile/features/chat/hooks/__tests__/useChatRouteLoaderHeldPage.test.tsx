import React, { useLayoutEffect, useState } from "react";
import { Text } from "react-native";
import { act, render, waitFor } from "@testing-library/react-native";

import { useChatMetadata } from "@/features/chat/hooks/useChatMetadata";
import { useChatRouteLoader } from "@/features/chat/hooks/useChatRouteLoader";
import { useChatViewVersion } from "@/features/chat/hooks/useChatViewVersion";
import { getCachedChat } from "@/features/chat/model/chatListCache";
import { clearAllCachedChatMessages, readCachedChatMessages } from "@/features/chat/model/messageCache";
import { IMAGE_GEN_PENDING_ASSISTANT_ID } from "@/features/images/model/imageGenMessages";
import { api, type Message } from "@/lib/api";

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));
jest.mock("@/features/chat/drawer/drawer", () => ({
  isDrawerOpenGlobal: () => false,
  getChatMutationRevision: () => 0,
  subscribeChatChanges: () => () => {},
  removeChatGlobal: jest.fn(),
  abandonActiveChatIfDeleted: jest.fn(),
  drawerClosed: { subscribe: () => () => {} },
}));
jest.mock("@/lib/api/client", () => ({
  ApiRequestError: jest.requireActual("@/lib/api/errorBody").ApiRequestError,
}));
jest.mock("expo-router", () => ({
  useFocusEffect: (effect: () => void) => jest.requireActual("react").useEffect(effect, [effect]),
  useRouter: () => ({}),
}));
jest.mock("@/lib/api", () => ({ api: { getChat: jest.fn(), listMessages: jest.fn() } }));
jest.mock("@/features/chat/model/chatListCache", () => {
  const getCachedChat = jest.fn((_id: string): unknown => undefined);
  return {
    getCachedChat, getFetchedChat: (id: string) => getCachedChat(id),
    getCachedChatList: () => undefined, subscribeChatList: () => () => {},
  };
});
jest.mock("expo-file-system/legacy", () => ({ cacheDirectory: null }));
jest.mock("@/features/chat/model/messageCache", () => ({
  ...jest.requireActual("@/features/chat/model/messageCache"),
  readCachedChatMessages: jest.fn(async () => null),
}));
jest.mock("@/features/chat/hooks/useChatHighlightScroll", () => ({
  useChatHighlightScroll: () => ({ highlightedMessageId: null }),
}));
jest.mock("@/features/chat/context/ComposerDraftContext", () => ({
  useComposerDraftApiOptional: () => ({ stashFailedDraftForThread: jest.fn() }),
}));

const id = (n: number) => `0190a000-0000-7000-8000-${String(n).padStart(12, "0")}`;
const msg = (n: number): Message => ({ id: id(n), role: n % 2 ? "assistant" : "user", content: `m${n}`, model: null, created_at: "t" });
const range = (from: number, to: number) => Array.from({ length: to - from + 1 }, (_, i) => msg(from + i));

type Turn = { streaming: boolean; imageGenerating: boolean };
const state = {} as { setOlderSeen: (value: boolean) => void; loadingOlder: boolean; loadOlderMessages: () => Promise<void>; messages: Message[];
  setMessages: React.Dispatch<React.SetStateAction<Message[]>> };

function Probe({ streaming, imageGenerating, route = "chat-1" }: Turn & { route?: string }) {
  const metadata = useChatMetadata(null);
  const [chatId, setChatId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const view = useChatViewVersion(route);
  const result = useChatRouteLoader({
    view, token: "token", routeChatId: route, routeHighlightMessage: undefined,
    router: { setParams: jest.fn() } as never,
    draft: {
      draftChatIdRef: { current: null }, draftProjectIdRef: { current: null }, draftQuizModeRef: { current: null },
      skipLoadForChatIdRef: { current: null }, creatingRef: { current: false },
      discardEmptyChat: jest.fn(), clearDraftChat: jest.fn(), prepareDraftChat: jest.fn(),
    } as never,
    chatId, setChatId: setChatId as never, editThread: setMessages as never, messages, streaming, imageGenerating,
    stopGeneration: jest.fn(), listRef: { current: null }, metadata,
    title: { awaitTitle: jest.fn(), handleFirstReply: jest.fn() }, showActionBanner: jest.fn(), t: (key) => key,
  });
  useLayoutEffect(() => {
    Object.assign(state, { setOlderSeen: result.setOlderSeen, loadingOlder: result.loadingOlder, loadOlderMessages: result.loadOlderMessages, messages, setMessages });
  }, [result.loadingOlder, result.loadOlderMessages, result.setOlderSeen, messages]);
  return <Text>{result.chatLoading ? "loading" : "ready"}</Text>;
}

beforeEach(async () => {
  jest.clearAllMocks();
  await clearAllCachedChatMessages();
  jest.mocked(getCachedChat).mockImplementation((id) => ({ id, title: "T", pinned: false, archived: false } as never));
  jest.mocked(readCachedChatMessages).mockResolvedValue(null);
  jest.mocked(api.listMessages).mockResolvedValue({ messages: range(680, 999), has_more: true });
});

// Review of #3166: through the route loader, a reply streaming and a picture being made each
// hold an older page at a full window: their rows are not the server's until the turn saves.
it.each([
  ["a reply streaming", { streaming: true, imageGenerating: false }, "streaming"],
  ["a picture being made", { streaming: false, imageGenerating: true }, IMAGE_GEN_PENDING_ASSISTANT_ID],
] as const)("holds an older page while %s", async (_name, turn, rowId) => {
  const view = await render(<Probe streaming={false} imageGenerating={false} />);
  await waitFor(() => expect(state.messages).toHaveLength(320));
  const opened = jest.mocked(api.listMessages).mock.calls.length;

  await act(async () => { state.setMessages((prev) => [...prev, { ...msg(1000), id: rowId, role: "assistant" }]); });
  await view.rerender(<Probe {...turn} />);
  await act(async () => { await state.loadOlderMessages(); });
  expect(api.listMessages).toHaveBeenCalledTimes(opened);
  expect(state.loadingOlder).toBe(true);
});

it("drops a released older read on navigation and admits paging in the next chat", async () => {
  const view = await render(<Probe streaming={false} imageGenerating={false} />);
  await waitFor(() => expect(state.messages).toHaveLength(320));
  const list = jest.mocked(api.listMessages);
  let finish!: (page: { messages: Message[]; has_more: boolean }) => void;
  const stalled = new Promise<{ messages: Message[]; has_more: boolean }>((resolve) => { finish = resolve; });
  list.mockClear().mockReturnValueOnce(stalled);
  await act(async () => {
    state.setOlderSeen(true);
    state.setMessages((prev) => [...prev, { ...msg(1001), id: "streaming" }]);
  });
  await act(async () => { await state.loadOlderMessages(); });
  expect(state.loadingOlder).toBe(true);
  expect(list).not.toHaveBeenCalled();
  await act(async () => { state.setMessages((prev) => prev.slice(0, -1)); });
  await waitFor(() => expect(list).toHaveBeenCalledTimes(1));
  list.mockResolvedValueOnce({ messages: range(10, 20), has_more: true });
  await view.rerender(<Probe streaming={false} imageGenerating={false} route="chat-2" />);
  await waitFor(() => expect(state.messages).toEqual(range(10, 20)));
  await act(async () => { finish({ messages: range(640, 679), has_more: true }); });
  expect(state.messages).toEqual(range(10, 20));
  expect(state.loadingOlder).toBe(false);
  list.mockResolvedValueOnce({ messages: range(1, 9), has_more: false });
  await act(async () => { await state.loadOlderMessages(); });
  expect(list).toHaveBeenLastCalledWith("token", "chat-2", expect.objectContaining({ before: msg(10).id }));
  expect(state.messages).toEqual(range(1, 20));
});
