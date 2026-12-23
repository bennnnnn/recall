import { act, renderHook } from "@testing-library/react-native";

import { useChatPageCacheWriter, useChatPageSync } from "@/features/chat/hooks/useChatPageCacheWriter";
import { chatPageReadAt, clearChatPageReads } from "@/features/chat/model/pageReads";

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));
jest.mock("@/lib/api", () => ({ api: {} }));
jest.mock("@/features/chat/model/chatListCache", () => ({ getCachedChat: () => undefined }));
// The page store's file is not under test.
jest.mock("expo-file-system/legacy", () => ({ cacheDirectory: null }));

beforeEach(() => clearChatPageReads());

describe("useChatPageSync", () => {
  it("rests the thread on a page that landed and notes it as the chat's newest read", async () => {
    const { result } = await renderHook(() => useChatPageSync());
    await act(async () => result.current.notePageRead("chat-a", { at: 1_000, outage: 0 }));
    expect(result.current.sync).toEqual({ chatId: "chat-a", fetchedAt: 1_000 });
    expect(chatPageReadAt("chat-a")).toBe(1_000);
  });

  it("rests nothing on a page left unmerged, and notes no read for it", async () => {
    const { result } = await renderHook(() => useChatPageSync());
    await act(async () => result.current.notePageUnmerged("chat-a"));
    expect(result.current.sync).toEqual({ chatId: "chat-a", fetchedAt: null });
    expect(chatPageReadAt("chat-a")).toBeUndefined();

    await act(async () => result.current.clearPageSync());
    expect(result.current.sync).toBeNull();
  });
});

// Review of #3190: leaving the chat dropped the stale page but left its request running.
describe("useChatPageCacheWriter", () => {
  it("cancels the read of an unmerged page when its chat is left", async () => {
    const resync = jest.fn((_id: string, _cancelled: () => boolean, _opts: { signal: AbortSignal }) => new Promise<void>(() => undefined));
    const options = (chatId: string) => ({
      chatId, routeChatId: chatId, messages: [], busy: false, hasMoreOlder: false, hasMoreNewer: false,
      sync: { chatId: "chat-a", fetchedAt: null }, resync,
    });
    const view = await renderHook((props: { chatId: string }) => useChatPageCacheWriter(options(props.chatId)),
      { initialProps: { chatId: "chat-a" } });
    expect(resync).toHaveBeenCalledWith("chat-a", expect.any(Function), { force: true, signal: expect.any(AbortSignal) });
    const signal = resync.mock.calls[0]![2].signal;
    expect(signal.aborted).toBe(false);
    await view.rerender({ chatId: "chat-b" });
    expect(signal.aborted).toBe(true);
  });
});
