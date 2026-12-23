import React, { useState } from "react";
import { Text } from "react-native";
import { act, render, waitFor } from "@testing-library/react-native";

import { useChatTitle } from "@/features/chat/hooks/useChatTitle";
import { emitAppEvent } from "@/lib/appEvents";

import { api } from "@/lib/api";
import { getCachedChat, noteChatTitleMissing, peekCreatedChat } from "@/features/chat/model/chatListCache";
import {
  insertChatGlobal,
  patchChatGlobal,
  setChatTitleGenerating,
  subscribeChatChanges,
} from "@/features/chat/drawer/drawer";
import type { Chat } from "@/lib/api";

let mockSession = 0;
let mockRevision = 0;
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => mockSession }));

jest.mock("@/lib/api", () => ({
  api: {
    getChat: jest.fn(),
  },
}));

jest.mock("@/features/chat/model/chatListCache", () => ({
  getCachedChat: jest.fn(),
  noteChatTitleMissing: jest.fn(),
  peekCreatedChat: jest.fn(),
}));

jest.mock("@/features/chat/drawer/drawer", () => {
  let pending: string | null = null;
  return {
    getChatMutationRevision: () => mockRevision,
    insertChatGlobal: jest.fn(),
    patchChatGlobal: jest.fn(),
    setChatTitleGenerating: jest.fn((id: string | null) => {
      pending = id;
    }),
    isChatTitleGenerating: jest.fn((id: string) => pending === id),
    subscribeChatChanges: jest.fn(),
  };
});

type ChatChange = (chatId: string, patch: Partial<Chat> | null) => void;
const changeListeners = new Set<ChatChange>();
/** A drawer edit, told as the drawer tells it (`publishChatChange`): the turn's title comes so too. */
function publishChatChange(chatId: string, patch: Partial<Chat> | null): void {
  mockRevision++;
  changeListeners.forEach((listener) => listener(chatId, patch));
}

const getChat = api.getChat as jest.Mock;
const peekCreated = peekCreatedChat as jest.Mock;
const listedChat = getCachedChat as jest.Mock;
const insertChat = insertChatGlobal as jest.Mock;
const patchChat = patchChatGlobal as jest.Mock;
const setGenerating = setChatTitleGenerating as jest.Mock;
const noteListChanged = noteChatTitleMissing as jest.Mock;
const WAITED = { waitForTitle: true };

const created = {
  id: "chat-a",
  title: null,
  model: "free-chat",
  pinned: false,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

type TitleHook = ReturnType<typeof useChatTitle>;
let current: TitleHook;
let screenTitle: string | null = null;

function Probe({ chatId }: { chatId: string | null }) {
  const [title, setTitle] = useState<string | null>(null);
  const result = useChatTitle({
    token: "tok",
    chatId,
    setChatTitle: setTitle,
  });
  React.useLayoutEffect(() => {
    screenTitle = title;
    current = result;
  }, [title, result]);
  return <Text>{title ?? "none"}</Text>;
}

describe("useChatTitle", () => {
  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
    screenTitle = null;
    mockSession = 0;
    mockRevision = 0;
    setGenerating(null);
    peekCreated.mockReturnValue(undefined);
    listedChat.mockReturnValue(undefined);
    getChat.mockResolvedValue({ title: "A's title" });
    changeListeners.clear();
    (subscribeChatChanges as jest.Mock).mockImplementation((listener: ChatChange) => {
      changeListeners.add(listener);
      return () => { changeListeners.delete(listener); };
    });
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  // 2026-11-08 feature test: GET /chats/{id} every 2 s until the topic job's title landed,
  // 47 reads in one run and two for one chat.
  it("reads a new chat at most once for its title, however long the title takes", async () => {
    peekCreated.mockReturnValue(created);
    getChat.mockResolvedValue({ ...created, title: null });
    await render(<Probe chatId="chat-a" />);
    await act(async () => { await current.handleFirstReply({ chatId: "chat-a", titleOnStream: false }); });
    await act(async () => { jest.advanceTimersByTime(60_000); });
    expect(getChat).toHaveBeenCalledTimes(1);
    expect(getChat).toHaveBeenCalledWith("tok", "chat-a", WAITED);
    // None came in the server's wait: the drawer reads it with the list.
    expect(noteListChanged).toHaveBeenCalledTimes(1);
    expect(setGenerating).toHaveBeenLastCalledWith(null);
  });

  it.each([true, false])("replaces a greeting's stale read when a title becomes due (stream %s)", async (titleOnStream) => {
    peekCreated.mockReturnValue(created);
    let finish!: (chat: { title: null }) => void;
    getChat.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }))
      .mockResolvedValueOnce({ ...created, title: "Entropy" });
    await render(<Probe chatId="chat-a" />);
    await act(async () => {
      const first = current.handleFirstReply({ chatId: "chat-a", titleOnStream: false });
      const next = current.handleFirstReply({ chatId: "chat-a", titleOnStream, titleDue: true });
      finish({ title: null });
      await jest.advanceTimersByTimeAsync(13_000);
      await Promise.all([first, next]);
    });
    expect(getChat).toHaveBeenCalledTimes(2);
    expect(screenTitle).toBe("Entropy");
    expect(noteListChanged).not.toHaveBeenCalled();
  });

  it("keeps the HTTP fallback when two replies request the same replacement", async () => {
    listedChat.mockReturnValue({ ...created, title: "Greeting" });
    insertChat.mockImplementation((chat: Chat) => publishChatChange(chat.id, chat));
    getChat.mockResolvedValue({ ...created, title: "Fotosíntesis" });
    await render(<Probe chatId="chat-a" />);
    await act(async () => {
      const reply = { chatId: "chat-a", titleOnStream: true, titleDue: true };
      const first = current.handleFirstReply(reply);
      const second = current.handleFirstReply(reply);
      await jest.advanceTimersByTimeAsync(60_000);
      await Promise.all([first, second]);
    });
    expect(getChat).toHaveBeenCalledTimes(1);
    expect(screenTitle).toBe("Fotosíntesis");
    insertChat.mockReset();
  });

  it("waits past a placeholder the server is replacing, and only then", async () => {
    // "Ayúdame con mi tarea" was named Greeting; a question over SSE renames it (`title_due`).
    listedChat.mockReturnValue({ ...created, title: "Greeting" });
    getChat.mockResolvedValue({ ...created, title: "Fotosíntesis" });
    await render(<Probe chatId="chat-a" />);
    await act(async () => { await current.handleFirstReply({ chatId: "chat-a", titleOnStream: false }); });
    expect(getChat).not.toHaveBeenCalled();
    await act(async () => {
      await current.handleFirstReply({ chatId: "chat-a", titleOnStream: false, titleDue: true });
    });
    expect(getChat).toHaveBeenCalledTimes(1);
    expect(getChat).toHaveBeenCalledWith("tok", "chat-a", WAITED);
    expect(patchChat).toHaveBeenCalledWith("chat-a", { title: "Fotosíntesis" });
    expect(screenTitle).toBe("Fotosíntesis");
  });

  it("does not read again after its one read failed", async () => {
    peekCreated.mockReturnValue(created);
    getChat.mockRejectedValue(new TypeError("Network request failed"));
    await render(<Probe chatId="chat-a" />);
    await act(async () => { await current.handleFirstReply({ chatId: "chat-a", titleOnStream: false }); });
    await act(async () => { jest.advanceTimersByTime(60_000); });
    expect(getChat).toHaveBeenCalledTimes(1);
    expect(noteListChanged).toHaveBeenCalledTimes(1);
    expect(setGenerating).toHaveBeenLastCalledWith(null);
  });

  it("reads nothing when the title comes on the turn's own stream", async () => {
    peekCreated.mockReturnValue(created);
    await render(<Probe chatId="chat-a" />);
    let pending!: Promise<void>;
    await act(async () => { pending = current.handleFirstReply({ chatId: "chat-a", titleOnStream: true }); });
    expect(insertChat).toHaveBeenCalledWith(created);
    expect(setGenerating).toHaveBeenLastCalledWith("chat-a");
    // The turn's title frame puts it in the drawer, which tells everyone.
    await act(async () => { publishChatChange("chat-a", { title: "Heater repair" }); await pending; });
    await act(async () => { jest.advanceTimersByTime(60_000); });
    expect(getChat).not.toHaveBeenCalled();
    expect(patchChat).not.toHaveBeenCalled();
    expect(noteListChanged).not.toHaveBeenCalled();
    expect(setGenerating).toHaveBeenLastCalledWith(null);
  });

  // Review 2026-11-09: a title the stream never brought was not read at all, and the header
  // stayed "New chat".
  it("reads the chat once when the stream title never came", async () => {
    peekCreated.mockReturnValue(created);
    getChat.mockResolvedValue({ ...created, title: "Late title" });
    await render(<Probe chatId="chat-a" />);
    await act(async () => { void current.handleFirstReply({ chatId: "chat-a", titleOnStream: true }); });
    expect(getChat).not.toHaveBeenCalled();
    await act(async () => { jest.advanceTimersByTime(12_000); });
    expect(getChat).toHaveBeenCalledTimes(1);
    expect(getChat).toHaveBeenCalledWith("tok", "chat-a", WAITED);
    expect(patchChat).toHaveBeenCalledWith("chat-a", { title: "Late title" });
    expect(screenTitle).toBe("Late title");
    expect(setGenerating).toHaveBeenLastCalledWith(null);
  });

  it("ignores a delayed empty frame once the fallback read has started", async () => {
    let finish!: (chat: { title: string }) => void;
    getChat.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    await render(<Probe chatId="chat-a" />);
    await act(async () => {
      const pending = current.awaitTitle("tok", "chat-a", true);
      await jest.advanceTimersByTimeAsync(13_000);
      emitAppEvent("chatTitleArrived", { chatId: "chat-a", title: null });
      finish({ title: "Entropy" });
      await pending;
    });
    expect(screenTitle).toBe("Entropy");
    expect(noteListChanged).not.toHaveBeenCalled();
  });

  it("ends the stream wait at the frame saying no title came, and reads the chat once", async () => {
    peekCreated.mockReturnValue(created);
    getChat.mockResolvedValue({ ...created, title: null });
    await render(<Probe chatId="chat-a" />);
    await act(async () => { void current.handleFirstReply({ chatId: "chat-a", titleOnStream: true }); });
    await act(async () => { emitAppEvent("chatTitleArrived", { chatId: "chat-b", title: null }); });
    expect(getChat).not.toHaveBeenCalled();
    await act(async () => { emitAppEvent("chatTitleArrived", { chatId: "chat-a", title: null }); });
    expect(getChat).toHaveBeenCalledTimes(1);
    // Still none: the drawer reads it with the list, and "Generating…" goes.
    expect(noteListChanged).toHaveBeenCalledWith("chat-a");
    expect(setGenerating).toHaveBeenLastCalledWith(null);
    await act(async () => { jest.advanceTimersByTime(60_000); });
    expect(getChat).toHaveBeenCalledTimes(1);
  });

  it("keeps a title frame that lands while the first reply's row is read", async () => {
    let resolve!: (value: object) => void;
    getChat.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
    await render(<Probe chatId="chat-a" />);
    let pending!: Promise<void>;
    await act(async () => { pending = current.handleFirstReply({ chatId: "chat-a", titleOnStream: true }); });
    await act(async () => {
      publishChatChange("chat-a", { title: "Heater repair" });
      resolve({ ...created, title: null });
      await pending;
    });
    expect(insertChat).toHaveBeenCalledWith({ ...created, title: "Heater repair" });
    expect(screenTitle).toBe("Heater repair");
    expect(getChat).toHaveBeenCalledTimes(1);
  });

  it.each([{ pinned: true }, { archived: true }])("keeps first-reply title discovery through %j", async (patch) => {
    let resolve!: (value: object) => void;
    getChat.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
    getChat.mockResolvedValue({ ...created, title: "Discovered topic" });
    await render(<Probe chatId="chat-a" />);
    let pending!: Promise<void>;
    await act(async () => { pending = current.handleFirstReply({ chatId: "chat-a", titleOnStream: false }); });
    await act(async () => {
      publishChatChange("chat-a", patch);
      resolve(created);
      await pending;
    });
    expect(insertChat).toHaveBeenCalledWith({ ...created, ...patch });
    expect(getChat).toHaveBeenCalledTimes(2);
    expect(getChat).toHaveBeenLastCalledWith("tok", "chat-a", WAITED);
    expect(patchChat).toHaveBeenCalledWith("chat-a", { title: "Discovered topic" });
    expect(screenTitle).toBe("Discovered topic");
  });

  it("keeps a rename and later metadata edits over a first-reply read", async () => {
    let resolve!: (value: object) => void;
    getChat.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
    await render(<Probe chatId="chat-a" />);
    let pending!: Promise<void>;
    await act(async () => { pending = current.handleFirstReply({ chatId: "chat-a", titleOnStream: false }); });
    await act(async () => {
      publishChatChange("chat-a", { title: "Mine", pinned: true });
      publishChatChange("chat-a", { archived: true, pinned: false });
      resolve({ ...created, title: "Old topic" });
      await pending;
    });
    expect(insertChat).toHaveBeenCalledWith({ ...created, title: "Mine", archived: true });
    expect(screenTitle).toBe("Mine");
    expect(getChat).toHaveBeenCalledTimes(1);
  });

  it.each(["delete", "logout", "unmount"])("discards a first-reply read after %s", async (change) => {
    let resolve!: (value: object) => void;
    getChat.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
    const view = await render(<Probe chatId="chat-a" />);
    let pending!: Promise<void>;
    await act(async () => { pending = current.handleFirstReply({ chatId: "chat-a", titleOnStream: false }); });
    if (change === "delete") publishChatChange("chat-a", null);
    if (change === "logout") mockSession++;
    if (change === "unmount") await view.unmount();
    await act(async () => { resolve({ ...created, title: "Old topic" }); await pending; });
    expect(insertChat).not.toHaveBeenCalled();
    expect(setGenerating).not.toHaveBeenCalledWith("chat-a");
    expect(screenTitle).toBeNull();
    expect(getChat).toHaveBeenCalledTimes(1);
  });

  it("does not apply a title from chat A to chat B's header", async () => {
    let resolveGet: (value: { title: string }) => void = () => {};
    getChat.mockImplementation(() => new Promise<{ title: string }>((resolve) => { resolveGet = resolve; }));
    const view = await act(async () => render(<Probe chatId="chat-a" />));
    await act(async () => {
      void current.awaitTitle("tok", "chat-a");
    });
    expect(getChat).toHaveBeenCalledWith("tok", "chat-a", WAITED);

    await act(async () => {
      view.rerender(<Probe chatId="chat-b" />);
    });
    await act(async () => {
      resolveGet({ title: "A's title" });
    });

    expect(screenTitle).toBeNull();
    expect(patchChat).toHaveBeenCalledWith("chat-a", { title: "A's title" });
  });

  it("does not stamp the first user line; asks once for the topic", async () => {
    peekCreated.mockReturnValue(created);
    getChat.mockResolvedValue({ title: "Tonight's leftovers" });

    await act(async () => {
      render(<Probe chatId="chat-a" />);
    });
    await act(async () => {
      void current.handleFirstReply({
        chatId: "chat-a", titleOnStream: false,
        firstUserText: "What's still open for me to finish tonight?",
      });
    });

    expect(insertChat).toHaveBeenCalledWith(created);
    await waitFor(() => {
      expect(patchChat).toHaveBeenCalledWith("chat-a", { title: "Tonight's leftovers" });
    });
    expect(getChat).toHaveBeenCalledTimes(1);
    expect(screenTitle).toBe("Tonight's leftovers");
  });

  it("uses Image for an attachment-only first send, then asks once for the topic", async () => {
    peekCreated.mockReturnValue(created);
    let resolveGet!: (value: { title: string }) => void;
    getChat.mockReturnValue(new Promise((resolve) => { resolveGet = resolve; }));

    await act(async () => {
      render(<Probe chatId="chat-a" />);
    });
    await act(async () => {
      void current.handleFirstReply({
        chatId: "chat-a", titleOnStream: false,
        firstUserText: "[Image: /attachments/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee/file]",
      });
    });

    expect(insertChat).toHaveBeenCalledWith({ ...created, title: "Image" });
    expect(screenTitle).toBe("Image");

    await act(async () => { resolveGet({ title: "Homework photo" }); });
    expect(patchChat).toHaveBeenCalledWith("chat-a", { title: "Homework photo" });
    expect(screenTitle).toBe("Homework photo");
  });

  it("does not read or wait when the drawer row already has a title", async () => {
    listedChat.mockReturnValue({ ...created, title: "Homework" });

    await act(async () => {
      render(<Probe chatId="chat-a" />);
    });
    await act(async () => {
      await current.handleFirstReply({ chatId: "chat-a", titleOnStream: false });
    });

    expect(getChat).not.toHaveBeenCalled();
    expect(screenTitle).toBe("Homework");

    await act(async () => {
      jest.advanceTimersByTime(10000);
    });
    expect(getChat).not.toHaveBeenCalled();
  });

  it("asks for an explicit chat id before React state has caught up", async () => {
    const fresh = { ...created, id: "chat-new" };
    peekCreated.mockImplementation((id: string) => (id === "chat-new" ? fresh : undefined));
    getChat.mockResolvedValue({ title: "Voice note" });

    await act(async () => {
      render(<Probe chatId={null} />);
    });
    await act(async () => {
      await current.handleFirstReply({ chatId: "chat-new", titleOnStream: false });
    });

    expect(insertChat).toHaveBeenCalledWith(fresh);
    expect(getChat).toHaveBeenCalledWith("tok", "chat-new", WAITED);
    expect(patchChat).toHaveBeenCalledWith("chat-new", { title: "Voice note" });
  });

  it("does not apply a first-reply lookup to a different header", async () => {
    let resolve!: (value: { id: string; title: string }) => void;
    getChat.mockReturnValue(new Promise((done) => { resolve = done; }));
    const view = await render(<Probe chatId="chat-a" />);
    let pending!: Promise<void>;
    await act(async () => { pending = current.handleFirstReply({ chatId: "chat-a", titleOnStream: false }); });
    await view.rerender(<Probe chatId="chat-b" />);
    await act(async () => {
      resolve({ id: "chat-a", title: "A only" });
      await pending;
    });
    expect(screenTitle).toBeNull();
    expect(insertChat).toHaveBeenCalledWith({ id: "chat-a", title: "A only" });
  });

  it("handles a reply for its own chat even after the route has changed", async () => {
    const view = await render(<Probe chatId="chat-a" />);
    await view.rerender(<Probe chatId="chat-b" />);
    peekCreated.mockImplementation((id: string) => id === "chat-a" ? created : undefined);
    getChat.mockResolvedValue({ ...created, title: "Photo homework" });
    await act(async () => {
      await current.handleFirstReply({ chatId: "chat-a", firstUserText: "[Image: local]", titleOnStream: false });
    });
    expect(insertChat).toHaveBeenCalledWith({ ...created, title: "Image" });
    expect(getChat).toHaveBeenCalledWith("tok", "chat-a", WAITED);
    expect(patchChat).toHaveBeenCalledWith("chat-a", { title: "Photo homework" });
    expect(screenTitle).toBeNull();
  });

  it.each(["rename", "logout", "unmount", "return"])('ignores a pending title after %s', async (change) => {
    let resolve!: (value: { title: string }) => void;
    getChat.mockReturnValue(new Promise((done) => { resolve = done; }));
    const view = await render(<Probe chatId="chat-a" />);
    let pending!: Promise<void>;
    await act(async () => { pending = current.awaitTitle("tok", "chat-a"); });
    if (change === "rename") publishChatChange("chat-a", { title: "Mine" });
    if (change === "logout") mockSession++;
    if (change === "unmount") await view.unmount();
    if (change === "return") {
      await view.rerender(<Probe chatId="chat-b" />);
      await view.rerender(<Probe chatId="chat-a" />);
    }
    await act(async () => {
      resolve({ title: "Old title" });
      await pending;
    });
    expect(screenTitle).toBeNull();
    if (change !== "return") expect(patchChat).not.toHaveBeenCalled();
  });

  // Review, 2026-11-07: with no list cached (Delete all dropped it), a pin made while the title
  // was awaited read as a deleted chat, and the new chat's title never arrived.
  it("keeps waiting through a pin made meanwhile, with no list cached", async () => {
    let resolve!: (value: { title: string }) => void;
    getChat.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
    await render(<Probe chatId="chat-a" />);
    let pending!: Promise<void>;
    await act(async () => { pending = current.awaitTitle("tok", "chat-a"); });
    publishChatChange("chat-a", { pinned: true });
    await act(async () => { resolve({ title: "A's title" }); await pending; });
    expect(listedChat).not.toHaveBeenCalled();
    expect(patchChat).toHaveBeenCalledWith("chat-a", { title: "A's title" });
    expect(screenTitle).toBe("A's title");
  });

  it("stops waiting for a chat deleted meanwhile, with no list cached", async () => {
    let resolve!: (value: { title: string }) => void;
    getChat.mockReturnValue(new Promise((done) => { resolve = done; }));
    await render(<Probe chatId="chat-a" />);
    let pending!: Promise<void>;
    await act(async () => { pending = current.awaitTitle("tok", "chat-a"); });
    publishChatChange("chat-a", null);
    await act(async () => { await pending; resolve({ title: "A's title" }); });
    expect(patchChat).not.toHaveBeenCalled();
    expect(noteListChanged).not.toHaveBeenCalled();
  });

  it("is not stopped by an edit to another chat", async () => {
    await render(<Probe chatId="chat-a" />);
    let pending!: Promise<void>;
    await act(async () => { pending = current.awaitTitle("tok", "chat-a"); });
    publishChatChange("chat-b", null);
    await act(async () => { await pending; });
    expect(patchChat).toHaveBeenCalledWith("chat-a", { title: "A's title" });
  });

  it("rejects retained title callbacks from an ended account session", async () => {
    const view = await render(<Probe chatId="chat-a" />);
    const stale = current;
    mockSession++;
    await view.rerender(<Probe chatId="chat-b" />);
    setGenerating.mockClear();
    await act(async () => {
      await stale.awaitTitle("tok", "chat-a");
      await stale.handleFirstReply({ chatId: "chat-a", titleOnStream: false });
    });
    expect(setGenerating).not.toHaveBeenCalled();
    expect(getChat).not.toHaveBeenCalled();
    expect(insertChat).not.toHaveBeenCalled();
  });

  it("drops the answer to its one read after unmount", async () => {
    let resolve!: (value: { title: string }) => void;
    getChat.mockReturnValue(new Promise((done) => { resolve = done; }));
    const view = await render(<Probe chatId="chat-a" />);
    let pending!: Promise<void>;
    await act(async () => { pending = current.awaitTitle("tok", "chat-a"); });
    await view.unmount();
    await act(async () => { resolve({ title: "Late" }); await pending; });
    await act(async () => { jest.advanceTimersByTime(60_000); });
    expect(getChat).toHaveBeenCalledTimes(1);
    expect(patchChat).not.toHaveBeenCalled();
  });

  it("treats a persisted short manual title as finished", async () => {
    listedChat.mockReturnValue({ id: "chat-a", title: "Chat", pinned: false });
    await render(<Probe chatId="chat-a" />);
    await act(async () => { void current.handleFirstReply({ chatId: "chat-a", titleOnStream: false }); });
    expect(screenTitle).toBe("Chat");
    expect(setGenerating).not.toHaveBeenCalledWith("chat-a");
    await act(async () => { jest.advanceTimersByTime(2000); });
    expect(getChat).not.toHaveBeenCalled();
  });
});
