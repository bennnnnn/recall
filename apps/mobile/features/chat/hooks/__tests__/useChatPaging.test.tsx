import { useState } from "react";
import { act, renderHook } from "@testing-library/react-native";

import { useChatPaging } from "@/features/chat/hooks/useChatPaging";
import { HELD_PAGE_WAIT_MS } from "@/features/chat/model/olderPageHold";
import { IMAGE_GEN_PENDING_ASSISTANT_ID } from "@/features/images/model/imageGenMessages";
import { api, type Message } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { writeCachedChatMessages } from "@/features/chat/model/messageCache";
import { onAppEvent } from "@/lib/appEvents";
import { registerConnectionCheck, registerConnectionDownNotice } from "@/lib/network/connectionLine";

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));
jest.mock("@/lib/api", () => ({ api: { listMessages: jest.fn() } }));
jest.mock("@/features/chat/model/messageCache", () => ({ writeCachedChatMessages: jest.fn(async () => undefined) }));

const id = (n: number) => `0190a000-0000-7000-8000-${String(n).padStart(12, "0")}`;
const msg = (n: number): Message => ({ id: id(n), role: n % 2 ? "assistant" : "user", content: `m${n}`, model: null, created_at: "t" });
const range = (from: number, to: number) => Array.from({ length: to - from + 1 }, (_, i) => msg(from + i));
const list = jest.mocked(api.listMessages);

/** `topSeen`: the list's "Load earlier" row on screen, the reader waiting at the top. */
async function setup(initial: Message[] = range(960, 999), more = true, topSeen = true) {
  const viewRef = { current: { version: 0 } };
  const activeChatRef = { current: "chat-1" as string | null };
  const banner = jest.fn();
  const hook = await renderHook(() => {
    const [messages, setMessages] = useState(initial);
    const [hasMoreOlder, setHasMoreOlder] = useState(more);
    const paging = useChatPaging({
      token: "token", chatId: "chat-1", chatLoading: false, messages, editThread: setMessages, hasMoreOlder,
      setHasMoreOlder, viewRef, activeChatRef, showActionBanner: banner, t: (key) => key,
    });
    return { paging, messages, hasMoreOlder, setMessages };
  });
  hook.result.current.paging.setOlderSeen(topSeen);
  return { hook, viewRef, banner };
}
const contents = (messages: Message[]) => messages.map((m) => m.content);

beforeEach(() => {
  jest.clearAllMocks();
  // A page a test queued and never read must not reach the next test.
  list.mockReset();
});

it("shows the window around a hit, with newer pages to follow (NET-18)", async () => {
  const { hook } = await setup();
  list.mockResolvedValueOnce({ messages: range(80, 119), has_more: true, has_more_after: true });
  let shown = false;
  await act(async () => { shown = await hook.result.current.paging.openAround(id(100)); });
  expect(shown).toBe(true);
  expect(list).toHaveBeenCalledWith("token", "chat-1", { limit: 40, around: id(100) });
  expect(contents(hook.result.current.messages)).toEqual(contents(range(80, 119)));
  expect(hook.result.current.hasMoreOlder).toBe(true);
  expect(hook.result.current.paging.newerPage).toMatchObject({ loading: false });
});

it("loads newer pages until the window meets the newest message", async () => {
  const { hook } = await setup();
  list.mockResolvedValueOnce({ messages: range(80, 119), has_more: true, has_more_after: true });
  await act(async () => { await hook.result.current.paging.openAround(id(100)); });
  list.mockResolvedValueOnce({ messages: range(120, 159), has_more: true, has_more_after: false });
  await act(async () => { await hook.result.current.paging.newerPage?.load(); });
  expect(list).toHaveBeenLastCalledWith("token", "chat-1", { limit: 40, after: id(119) });
  expect(contents(hook.result.current.messages)).toEqual(contents(range(80, 159)));
  expect(hook.result.current.paging.newerPage).toBeNull();
});

// Review of #3166: a newer page cuts the oldest rows, unless the reader went back up to them
// (a status-bar tap) before it landed; then the oldest stay and "Load newer" stays below.
it.each([
  ["at the bottom", { oldest: 410, newest: 419 }, 140, 459],
  ["back up at the oldest rows", { oldest: 100, newest: 110 }, 100, 419],
])("keeps the rows on screen when a newer page lands with the reader %s", async (_name, seen, first, last) => {
  const { hook } = await setup();
  list.mockResolvedValueOnce({ messages: range(100, 419), has_more: true, has_more_after: true });
  await act(async () => { await hook.result.current.paging.openAround(id(260)); });
  let land: (page: { messages: Message[]; has_more: boolean; has_more_after: boolean }) => void = () => {};
  list.mockReturnValueOnce(new Promise((resolve) => { land = resolve; }));
  let loading!: Promise<void> | undefined;
  await act(async () => { loading = hook.result.current.paging.newerPage?.load(); });
  await act(async () => { hook.result.current.paging.setSeenRows({ oldest: id(seen.oldest), newest: id(seen.newest) }); });
  await act(async () => {
    land({ messages: range(420, 459), has_more: true, has_more_after: true });
    await loading;
  });
  expect(hook.result.current.messages).toEqual(range(first, last));
  expect(hook.result.current.paging.newerPage).not.toBeNull();
  expect(hook.result.current.hasMoreOlder).toBe(true);
});

it("goes back to the newest page, for a send from a window", async () => {
  const { hook } = await setup();
  list.mockResolvedValueOnce({ messages: range(80, 119), has_more: true, has_more_after: true });
  await act(async () => { await hook.result.current.paging.openAround(id(100)); });
  list.mockResolvedValueOnce({ messages: range(960, 999), has_more: true });
  let outcome: string | undefined;
  await act(async () => { outcome = await hook.result.current.paging.jumpToLatest(); });
  expect(outcome).toBe("shown");
  expect(list).toHaveBeenLastCalledWith("token", "chat-1", { limit: 40 });
  expect(contents(hook.result.current.messages)).toEqual(contents(range(960, 999)));
  expect(hook.result.current.paging.newerPage).toBeNull();
  expect(writeCachedChatMessages).toHaveBeenCalledWith("chat-1", range(960, 999), true);
});

it("reads the newest page, not the one after a send made when it could not be read", async () => {
  // A page read after the new message skipped every one between it and the old window (#3204).
  const { hook } = await setup();
  list.mockResolvedValueOnce({ messages: range(80, 119), has_more: true, has_more_after: true });
  await act(async () => { await hook.result.current.paging.openAround(id(100)); });
  list.mockRejectedValueOnce(new Error("down"));
  let outcome: string | undefined;
  await act(async () => { outcome = await hook.result.current.paging.jumpToLatest(); });
  expect(outcome).toBe("failed");
  await act(async () => { hook.result.current.setMessages((rows) => [...rows, msg(1000)]); }); // sent anyway

  list.mockResolvedValueOnce({ messages: range(961, 1000), has_more: true });
  await act(async () => { await hook.result.current.paging.newerPage?.load(); });
  expect(list).toHaveBeenLastCalledWith("token", "chat-1", { limit: 40 });
  expect(contents(hook.result.current.messages)).toEqual(contents(range(961, 1000)));
  expect(hook.result.current.paging.newerPage).toBeNull();
});

it("waits for a reply being written, then shows the newest page being read", async () => {
  const { hook } = await setup();
  list.mockResolvedValueOnce({ messages: range(80, 119), has_more: true, has_more_after: true });
  await act(async () => { await hook.result.current.paging.openAround(id(100)); });
  list.mockRejectedValueOnce(new Error("down"));
  await act(async () => { await hook.result.current.paging.jumpToLatest(); });
  const writing = { ...msg(1001), id: "streaming" };
  await act(async () => { hook.result.current.setMessages((rows) => [...rows, writing]); });
  await act(async () => { await hook.result.current.paging.newerPage?.load(); });
  expect(list).toHaveBeenCalledTimes(2); // nothing read over it
  expect(hook.result.current.messages.at(-1)).toBe(writing);

  await act(async () => { hook.result.current.setMessages((rows) => rows.with(-1, msg(1001))); });
  let land!: (page: { messages: Message[]; has_more: boolean }) => void;
  list.mockReturnValueOnce(new Promise((resolve) => { land = resolve; }));
  await act(async () => { void hook.result.current.paging.newerPage?.load(); });
  expect(hook.result.current.paging.newerPage?.loading).toBe(true);
  await act(async () => { land({ messages: range(962, 1001), has_more: true }); });
  expect(contents(hook.result.current.messages)).toEqual(contents(range(962, 1001)));
  expect(hook.result.current.paging.newerPage).toBeNull();
});

it("keeps the turn being written under the newest page the scroll button reads", async () => {
  const { hook } = await setup();
  list.mockResolvedValueOnce({ messages: range(80, 119), has_more: true, has_more_after: true });
  await act(async () => { await hook.result.current.paging.openAround(id(100)); });
  list.mockRejectedValueOnce(new Error("down"));
  await act(async () => { await hook.result.current.paging.jumpToLatest(); });
  const asked: Message = { ...msg(1000), id: "local-1", role: "user", client_message_id: "sent-1" };
  const writing: Message = { ...msg(1001), id: "streaming", role: "assistant" };
  await act(async () => { hook.result.current.setMessages((rows) => [...rows, asked, writing]); });

  list.mockResolvedValueOnce({ messages: range(960, 999), has_more: true });
  await act(async () => { await hook.result.current.paging.jumpToLatest(); });
  expect(contents(hook.result.current.messages)).toEqual(contents(range(960, 1001)));

  // The question saved meanwhile is the page's own row; the reply is still being written.
  const saved: Message = { ...asked, id: id(1000) };
  list.mockResolvedValueOnce({ messages: [...range(961, 999), saved], has_more: true });
  await act(async () => { await hook.result.current.paging.jumpToLatest(); });
  expect(hook.result.current.messages.slice(-2).map((row) => row.id)).toEqual([id(1000), "streaming"]);
});

it("keeps a reply that was saved while the newest page was being read", async () => {
  const { hook } = await setup();
  list.mockResolvedValueOnce({ messages: range(80, 119), has_more: true, has_more_after: true });
  await act(async () => { await hook.result.current.paging.openAround(id(100)); });
  list.mockRejectedValueOnce(new Error("down"));
  await act(async () => { await hook.result.current.paging.jumpToLatest(); });
  await act(async () => { hook.result.current.setMessages((rows) => [...rows, msg(1000), { ...msg(1001), id: "streaming" }]); });
  let land!: (page: { messages: Message[]; has_more: boolean }) => void;
  list.mockReturnValueOnce(new Promise((resolve) => { land = resolve; }));
  let jump!: Promise<unknown>;
  await act(async () => { jump = hook.result.current.paging.jumpToLatest(); });
  await act(async () => { hook.result.current.setMessages((rows) => rows.with(-1, msg(1001))); }); // done
  await act(async () => { land({ messages: range(961, 1000), has_more: true }); await jump; });
  expect(contents(hook.result.current.messages)).toEqual(contents(range(961, 1001)));
});

it.each([[false, 119], [true, 999]])("shows the newest page a hung-up call asked for only when a send waits for it too (%s)", async (sent, last) => {
  const { hook } = await setup();
  list.mockResolvedValueOnce({ messages: range(80, 119), has_more: true, has_more_after: true });
  await act(async () => { await hook.result.current.paging.openAround(id(100)); });
  let land!: (page: { messages: Message[]; has_more: boolean }) => void;
  list.mockReturnValueOnce(new Promise((resolve) => { land = resolve; }));
  let open = true;
  let jump!: Promise<unknown>;
  await act(async () => {
    jump = hook.result.current.paging.jumpToLatest(undefined, () => open);
    if (sent) void hook.result.current.paging.jumpToLatest();
  });
  open = false;
  await act(async () => { land({ messages: range(960, 999), has_more: true }); });
  expect(await jump).toBe(sent ? "shown" : "left");
  expect(hook.result.current.messages.at(-1)?.id).toBe(id(last));
});

it.each([[false, true], [true, false]])("lets another read go first only once no one waits for the newest page (waited for: %s)", async (open, opens) => {
  const { hook } = await setup();
  list.mockReturnValueOnce(new Promise(() => {}));
  await act(async () => { void hook.result.current.paging.jumpToLatest(undefined, () => open); });
  list.mockResolvedValueOnce({ messages: range(80, 119), has_more: true, has_more_after: true });
  let opened = !opens;
  await act(async () => { opened = await hook.result.current.paging.openAround(id(100)); });
  expect(opened).toBe(opens);
});

describe("Load newer after the newest page could not be read", () => {
  async function failedJump() {
    const view = await setup();
    list.mockResolvedValueOnce({ messages: range(80, 119), has_more: true, has_more_after: true });
    await act(async () => { await view.hook.result.current.paging.openAround(id(100)); });
    list.mockRejectedValueOnce(new Error("down"));
    await act(async () => { await view.hook.result.current.paging.jumpToLatest(); });
    return view;
  }
  const loadNewer = async ({ hook }: Awaited<ReturnType<typeof setup>>) => {
    list.mockResolvedValueOnce({ messages: range(120, 159), has_more: true, has_more_after: true });
    await act(async () => { await hook.result.current.paging.newerPage?.load(); });
  };

  it("goes on from the old window when nothing was sent since", async () => {
    const view = await failedJump();
    await loadNewer(view);
    expect(list).toHaveBeenLastCalledWith("token", "chat-1", { limit: 40, after: id(119) });
    list.mockResolvedValueOnce({ messages: range(160, 199), has_more: true, has_more_after: true });
    await act(async () => { await view.hook.result.current.paging.newerPage?.load(); });
    expect(list).toHaveBeenLastCalledWith("token", "chat-1", { limit: 40, after: id(159) });
    expect(contents(view.hook.result.current.messages)).toEqual(contents(range(80, 199)));
  });

  it.each([
    ["the chat is opened again", true],
    ["another old message is opened", false],
  ])("goes on from the new window once %s", async (_name, reset) => {
    const view = await failedJump();
    const { hook } = view;
    await act(async () => { hook.result.current.setMessages((rows) => [...rows, msg(1000)]); });
    if (reset) await act(async () => { hook.result.current.paging.resetPaging(); });
    list.mockResolvedValueOnce({ messages: range(80, 119), has_more: true, has_more_after: true });
    await act(async () => { await hook.result.current.paging.openAround(id(100)); });
    await act(async () => { hook.result.current.setMessages((rows) => [...rows.slice(1), msg(120)]); });
    await loadNewer(view);
    expect(list).toHaveBeenLastCalledWith("token", "chat-1", { limit: 40, after: id(120) });
  });

  it("reads the newest page even when the last reply was never saved", async () => {
    const { hook } = await failedJump();
    await act(async () => { hook.result.current.setMessages((rows) => [...rows, msg(1000), { ...msg(1001), id: "streamed-1", replyNotSaved: true }]); });
    list.mockResolvedValueOnce({ messages: range(961, 1000), has_more: true });
    await act(async () => { await hook.result.current.paging.newerPage?.load(); });
    expect(list).toHaveBeenLastCalledWith("token", "chat-1", { limit: 40 });
    expect(hook.result.current.messages.at(-1)?.id).toBe("streamed-1");
  });

  it("goes on page by page once older pages cut the rows sent since", async () => {
    const { hook } = await failedJump();
    await act(async () => { hook.result.current.setMessages((rows) => [...rows, msg(1000)]); });
    for (let first = 80; hook.result.current.messages.at(-1)?.id === id(1000); first -= 40) {
      const page = first > 0 ? range(first - 40, first - 1) : Array.from({ length: 40 }, (_, at) => ({ ...msg(2000 - first + at), content: `before ${first + at}` }));
      list.mockResolvedValueOnce({ messages: page, has_more: true });
      await act(async () => { hook.result.current.paging.setSeenRows(null); await hook.result.current.paging.loadOlderMessages(); });
    }
    const last = hook.result.current.messages.at(-1)!.id;
    list.mockResolvedValueOnce({ messages: [], has_more: true, has_more_after: false });
    await act(async () => { await hook.result.current.paging.newerPage?.load(); });
    expect(list).toHaveBeenLastCalledWith("token", "chat-1", { limit: 40, after: last });
  });

  it("still reads the newest page when older pages cut only part of the turn past the gap", async () => {
    const { hook } = await failedJump();
    // 279 rows of the window, then a turn saved by the server.
    await act(async () => { hook.result.current.setMessages([...range(80, 119), msg(1000), msg(1001)]); });
    const before = (from: number) => Array.from({ length: 40 }, (_, at) => ({ ...msg(3000 + from * 40 + at) }));
    for (let page = 0; page < 6; page += 1) {
      list.mockResolvedValueOnce({ messages: before(page), has_more: true });
      await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
    }
    list.mockResolvedValueOnce({ messages: before(6).slice(0, 39), has_more: true });
    await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
    expect(hook.result.current.messages.at(-1)?.id).toBe(id(1000)); // the reply is cut, the question stays
    list.mockResolvedValueOnce({ messages: range(962, 1001), has_more: true });
    await act(async () => { await hook.result.current.paging.newerPage?.load(); });
    expect(list).toHaveBeenLastCalledWith("token", "chat-1", { limit: 40 });
  });

  it("says newer messages could not be loaded when it fails again", async () => {
    const { hook, banner } = await failedJump();
    await act(async () => { hook.result.current.setMessages((rows) => [...rows, msg(1000)]); });
    banner.mockClear();
    list.mockRejectedValueOnce(new Error("down"));
    await act(async () => { await hook.result.current.paging.newerPage?.load(); });
    expect(banner.mock.calls.map(([text]) => text)).toEqual(["chat.load_newer_failed"]);
  });
});

it("leaves another chat's Load newer loading when the last one's read comes back", async () => {
  const { hook, viewRef } = await setup();
  const old = { messages: range(80, 119), has_more: true, has_more_after: true };
  list.mockResolvedValueOnce(old);
  await act(async () => { await hook.result.current.paging.openAround(id(100)); });
  list.mockRejectedValueOnce(new Error("down"));
  await act(async () => { await hook.result.current.paging.jumpToLatest(); });
  await act(async () => { hook.result.current.setMessages((rows) => [...rows, msg(1000)]); }); // sent anyway
  let landFirst!: (page: { messages: Message[]; has_more: boolean }) => void;
  list.mockReturnValueOnce(new Promise((resolve) => { landFirst = resolve; }));
  await act(async () => { void hook.result.current.paging.newerPage?.load(); });
  expect(list).toHaveBeenLastCalledWith("token", "chat-1", { limit: 40 });

  viewRef.current = { version: 1 }; // another chat
  await act(async () => { hook.result.current.paging.resetPaging(); });
  list.mockResolvedValueOnce(old);
  await act(async () => { await hook.result.current.paging.openAround(id(100)); });
  list.mockReturnValueOnce(new Promise(() => {}));
  await act(async () => { void hook.result.current.paging.newerPage?.load(); });
  await act(async () => { landFirst({ messages: range(960, 999), has_more: true }); });
  expect(hook.result.current.paging.newerPage?.loading).toBe(true);
});

it("opens no old window once the end was asked for", async () => {
  // A call or a send that went on at the newest page would have its turn under that window.
  const { hook } = await setup();
  let land!: (page: { messages: Message[]; has_more: boolean; has_more_after: boolean }) => void;
  list.mockReturnValueOnce(new Promise((resolve) => { land = resolve; }));
  let shown: boolean | undefined;
  await act(async () => {
    const opening = hook.result.current.paging.openAround(id(100));
    hook.result.current.paging.preferLatest();
    land({ messages: range(80, 119), has_more: true, has_more_after: true });
    shown = await opening;
  });
  expect(shown).toBe(false);
  expect(contents(hook.result.current.messages)).toEqual(contents(range(960, 999)));
});

it("says nothing when an old window no longer wanted could not be read", async () => {
  const { hook, banner } = await setup();
  list.mockRejectedValueOnce(new Error("down"));
  await act(async () => {
    const opening = hook.result.current.paging.openAround(id(100));
    hook.result.current.paging.preferLatest();
    await opening;
  });
  expect(banner).not.toHaveBeenCalled();
  list.mockRejectedValueOnce(new Error("down"));
  await act(async () => { await hook.result.current.paging.openAround(id(100)); });
  expect(banner).toHaveBeenCalledTimes(1);
});

it("shows no offline card for a newest page nobody wants any more", async () => {
  const { hook, banner } = await setup();
  const down = jest.fn();
  const stops = [registerConnectionCheck(async () => "no_internet"), registerConnectionDownNotice(down)];
  let fail!: (error: Error) => void;
  const read = (wanted: () => boolean) => {
    list.mockReturnValueOnce(new Promise((_resolve, reject) => { fail = reject; }));
    return hook.result.current.paging.jumpToLatest(undefined, wanted);
  };
  let wanted = true;
  await act(async () => {
    const reading = read(() => wanted);
    wanted = false; // hung up
    fail(new TypeError("Network request failed"));
    await reading;
  });
  expect(down).not.toHaveBeenCalled();
  await act(async () => {
    const reading = read(() => true);
    fail(new TypeError("Network request failed"));
    await reading;
  });
  expect(down).toHaveBeenCalledTimes(1);
  expect(banner).not.toHaveBeenCalled();
  stops.forEach((stop) => stop());
});

it("says a shared newest page failed in the words of who still waits for it", async () => {
  const { hook, banner } = await setup();
  let fail!: (error: Error) => void;
  list.mockReturnValueOnce(new Promise((_resolve, reject) => { fail = reject; }));
  await act(async () => {
    const call = hook.result.current.paging.jumpToLatest("chat.load_failed", () => false); // hung up
    const tap = hook.result.current.paging.jumpToLatest("chat.load_newer_failed");
    fail(new Error("down"));
    await Promise.all([call, tap]);
  });
  expect(banner.mock.calls.map((call) => call[0])).toEqual(["chat.load_newer_failed"]);
});

it("says the newest page was left when the view moved on under its read", async () => {
  const { hook, viewRef } = await setup();
  let land!: (page: { messages: Message[]; has_more: boolean }) => void;
  list.mockReturnValueOnce(new Promise((resolve) => { land = resolve; }));
  let outcome: string | undefined;
  await act(async () => {
    const jump = hook.result.current.paging.jumpToLatest();
    viewRef.current = { version: 1 };
    land({ messages: range(1, 5), has_more: false });
    outcome = await jump;
  });
  expect(outcome).toBe("left");
});

it("prepends older pages above the thread", async () => {
  const { hook } = await setup(range(960, 999));
  list.mockResolvedValueOnce({ messages: range(920, 959), has_more: false });
  await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
  expect(list).toHaveBeenCalledWith("token", "chat-1", { limit: 40, before: id(960) });
  expect(contents(hook.result.current.messages)).toEqual(contents(range(920, 999)));
  expect(hook.result.current.hasMoreOlder).toBe(false);
});

// Review of #2621, round 2: a page read that finds the chat deleted elsewhere takes the chat
// away (its row, thread and files, and the open screen), with no "Something went wrong".
it.each(["older", "newer", "around", "latest"] as const)("takes the chat away when the %s page finds it gone", async (page) => {
  const deleted: string[] = [];
  const stop = onAppEvent("chatsDeleted", ({ chatIds }) => void deleted.push(...chatIds));
  try {
    const { hook, banner } = await setup();
    if (page === "newer") {
      list.mockResolvedValueOnce({ messages: range(80, 119), has_more: true, has_more_after: true });
      await act(async () => { await hook.result.current.paging.openAround(id(100)); });
    }
    list.mockRejectedValueOnce(new ApiRequestError(404, JSON.stringify({ detail: "Chat not found" })));
    await act(async () => {
      if (page === "older") await hook.result.current.paging.loadOlderMessages();
      if (page === "newer") await hook.result.current.paging.newerPage?.load();
      if (page === "around") await hook.result.current.paging.openAround(id(100));
      if (page === "latest") expect(await hook.result.current.paging.jumpToLatest()).not.toBe("shown");
    });
    expect(deleted).toEqual(["chat-1"]);
    expect(banner).not.toHaveBeenCalled();
  } finally {
    stop();
  }
});

it("drops a window that arrives after the view moved on", async () => {
  const { hook, viewRef } = await setup();
  let resolve!: (page: { messages: Message[]; has_more: boolean; has_more_after: boolean }) => void;
  list.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  let pending!: Promise<boolean>;
  await act(async () => { pending = hook.result.current.paging.openAround(id(100)); });
  viewRef.current.version += 1;
  await act(async () => { resolve({ messages: range(80, 119), has_more: true, has_more_after: true }); await pending; });
  expect(contents(hook.result.current.messages)).toEqual(contents(range(960, 999)));
  expect(hook.result.current.paging.newerPage).toBeNull();
});

it("says so when the window cannot be read", async () => {
  const { hook, banner } = await setup();
  list.mockRejectedValueOnce(Object.assign(new Error("Request failed: 500"), { status: 500 }));
  let shown = true;
  await act(async () => { shown = await hook.result.current.paging.openAround(id(100)); });
  expect(shown).toBe(false);
  expect(banner).toHaveBeenCalledWith("chat.load_failed", "alert-circle", "error");
});

// The message guide review, 2026-12-19: a failed older page said "Couldn't load this chat" in
// the success banner's colours. Each page says which it could not read, as an error.
it.each([
  ["older", "chat.load_older_failed"],
  ["newer", "chat.load_newer_failed"],
] as const)("says the %s page failed, as an error", async (page, line) => {
  const { hook, banner } = await setup();
  list.mockResolvedValueOnce({ messages: range(80, 119), has_more: true, has_more_after: true });
  await act(async () => { await hook.result.current.paging.openAround(id(100)); });
  list.mockRejectedValueOnce(Object.assign(new Error("Request failed: 500"), { status: 500 }));
  await act(async () => {
    if (page === "older") await hook.result.current.paging.loadOlderMessages();
    else await hook.result.current.paging.newerPage?.load();
  });
  expect(banner).toHaveBeenCalledTimes(1);
  expect(banner).toHaveBeenCalledWith(line, "alert-circle", "error");
});

// The owner, 2026-12-07: a lost connection is never a popup; the chat's offline card says it.
it.each([
  ["down", "no_internet", 0],
  ["up", "online", 1],
] as const)("with the connection %s (%s), a read that got no answer is said %i time(s)", async (_, found, said) => {
  const release = registerConnectionCheck(() => Promise.resolve(found));
  try {
    const { hook, banner } = await setup();
    list.mockRejectedValueOnce(new TypeError("Network request failed"));
    await act(async () => { await hook.result.current.paging.openAround(id(100)); });
    await act(async () => { await Promise.resolve(); });
    expect(banner).toHaveBeenCalledTimes(said);
  } finally {
    release();
  }
});

const staleAnchor = () =>
  new ApiRequestError(422, JSON.stringify({ detail: { code: "invalid_cursor", message: "This page link is no longer valid." } }));

it("reads the newest page again when an older page's anchor is gone (a regenerate)", async () => {
  const { hook, banner } = await setup(range(960, 999));
  list.mockRejectedValueOnce(staleAnchor());
  list.mockResolvedValueOnce({ messages: range(961, 1000), has_more: true });
  await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
  expect(list).toHaveBeenLastCalledWith("token", "chat-1", { limit: 40 });
  expect(contents(hook.result.current.messages)).toEqual(contents(range(961, 1000)));
  expect(hook.result.current.hasMoreOlder).toBe(true);
  expect(banner).not.toHaveBeenCalled();
});

it("reads the newest page again when a newer page's anchor is gone", async () => {
  const { hook, banner } = await setup();
  list.mockResolvedValueOnce({ messages: range(80, 119), has_more: true, has_more_after: true });
  await act(async () => { await hook.result.current.paging.openAround(id(100)); });
  list.mockRejectedValueOnce(staleAnchor());
  list.mockResolvedValueOnce({ messages: range(960, 999), has_more: true });
  await act(async () => { await hook.result.current.paging.newerPage?.load(); });
  expect(list).toHaveBeenLastCalledWith("token", "chat-1", { limit: 40 });
  expect(contents(hook.result.current.messages)).toEqual(contents(range(960, 999)));
  expect(hook.result.current.paging.newerPage).toBeNull();
  expect(banner).not.toHaveBeenCalled();
});

it("opens no window, quietly, around a hit whose message is gone", async () => {
  const { hook, banner } = await setup();
  list.mockRejectedValueOnce(staleAnchor());
  let shown = true;
  await act(async () => { shown = await hook.result.current.paging.openAround(id(100)); });
  expect(shown).toBe(false);
  expect(banner).not.toHaveBeenCalled();
});

it("pages through 2,000 messages in both directions within eight pages", async () => {
  const { hook } = await setup(range(1960, 1999));
  for (let end = 1959; end >= 39; end -= 40) {
    list.mockResolvedValueOnce({ messages: range(end - 39, end), has_more: end > 39 });
    await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
    expect(list).toHaveBeenLastCalledWith("token", "chat-1", { before: id(end + 1), limit: 40 });
    expect(contents(hook.result.current.messages)).toEqual(contents(range(end - 39, Math.min(1999, end + 280))));
  }
  expect(hook.result.current.hasMoreOlder).toBe(false);
  for (let start = 320; start < 2000; start += 40) {
    list.mockResolvedValueOnce({ messages: range(start, start + 39), has_more: true, has_more_after: start < 1960 });
    await act(async () => { await hook.result.current.paging.newerPage?.load(); });
    expect(list).toHaveBeenLastCalledWith("token", "chat-1", { after: id(start - 1), limit: 40 });
    expect(contents(hook.result.current.messages)).toEqual(contents(range(start - 280, start + 39)));
    expect(hook.result.current.hasMoreOlder).toBe(true);
  }
  expect(hook.result.current.paging.newerPage).toBeNull();
});

it.each(["older", "newer"])("prioritizes a send over an outstanding %s page read", async (direction) => {
  const { hook } = await setup(range(680, 999));
  list.mockResolvedValueOnce({ messages: range(640, 679), has_more: true });
  await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
  let finish!: () => void;
  list.mockImplementationOnce(() => new Promise((resolve) => {
    finish = () => resolve({ messages: direction === "older" ? range(600, 639) : range(960, 999), has_more: true });
  }));
  let loading!: Promise<void>;
  await act(async () => {
    const { paging } = hook.result.current;
    loading = direction === "older" ? paging.loadOlderMessages() : paging.newerPage!.load();
  });
  list.mockResolvedValueOnce({ messages: range(960, 999), has_more: true });
  await act(async () => { await hook.result.current.paging.jumpToLatest(); });
  expect(list).toHaveBeenLastCalledWith("token", "chat-1", { limit: 40 });
  expect(contents(hook.result.current.messages)).toEqual(contents(range(960, 999)));
  await act(async () => { finish(); await loading; });
  expect(contents(hook.result.current.messages)).toEqual(contents(range(960, 999)));
  expect(hook.result.current.paging.newerPage).toBeNull();
  expect(hook.result.current.paging.loadingOlder).toBe(false);
});

it("shares the same jump when Send and scroll both need the latest page", async () => {
  const { hook } = await setup(range(680, 999));
  list.mockResolvedValueOnce({ messages: range(640, 679), has_more: true });
  await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
  let finish!: () => void;
  list.mockImplementationOnce(() => new Promise((resolve) => {
    finish = () => resolve({ messages: range(960, 999), has_more: true });
  }));
  const send = jest.fn();
  const scroll = jest.fn();
  await act(async () => {
    void hook.result.current.paging.jumpToLatest().then(send);
    void hook.result.current.paging.jumpToLatest().then(scroll);
  });
  expect(list).toHaveBeenCalledTimes(2);
  expect(send).not.toHaveBeenCalled();
  expect(scroll).not.toHaveBeenCalled();
  await act(async () => { finish(); });
  expect(send).toHaveBeenCalledTimes(1);
  expect(scroll).toHaveBeenCalledTimes(1);
  expect(contents(hook.result.current.messages)).toEqual(contents(range(960, 999)));
  expect(hook.result.current.paging.newerPage).toBeNull();
});

it("bounds the live end when a turn completes without loading another page", async () => {
  const { hook } = await setup(range(0, 319), false);
  expect(hook.result.current.hasMoreOlder).toBe(false);
  await act(async () => {
    hook.result.current.setMessages((prev) => [...prev, msg(320), { ...msg(321), id: "streaming" }]);
  });
  expect(hook.result.current.messages[0].id).toBe(id(0));
  expect(hook.result.current.messages.at(-1)?.id).toBe("streaming");
  await act(async () => {
    hook.result.current.setMessages((prev) => [...prev.slice(0, -1), msg(321)]);
  });
  expect(contents(hook.result.current.messages)).toEqual(contents(range(2, 321)));
  expect(hook.result.current.hasMoreOlder).toBe(true);
  expect(hook.result.current.paging.newerPage).toBeNull();
  expect(list).not.toHaveBeenCalled();
});

it("keeps a newly completed turn when the older read predates the send", async () => {
  const { hook } = await setup(range(720, 999));
  let finish!: () => void;
  list.mockImplementationOnce(() => new Promise((resolve) => {
    finish = () => resolve({ messages: range(680, 719), has_more: true });
  }));
  let loading!: Promise<void>;
  await act(async () => { loading = hook.result.current.paging.loadOlderMessages(); });
  await act(async () => { hook.result.current.setMessages((prev) => [...prev, msg(1000), msg(1001)]); });
  await act(async () => { finish(); await loading; });
  expect(contents(hook.result.current.messages)).toEqual(contents(range(720, 1001)));
  expect(hook.result.current.paging.newerPage).toBeNull();
  expect(hook.result.current.paging.loadingOlder).toBe(false);
});

it("keeps the unsaved tail when older pages arrive", async () => {
  // Below the window by more than a page: read at once (a fuller thread waits, below).
  const pending = { ...msg(999), id: "local-reply" };
  const { hook } = await setup([...range(760, 998), pending]);
  list.mockResolvedValueOnce({ messages: range(720, 759), has_more: true });
  await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
  expect(hook.result.current.messages).toHaveLength(280);
  expect(hook.result.current.messages.at(-1)).toBe(pending);
  expect(hook.result.current.paging.newerPage).toBeNull();
});

// Perf audit 2026-12-20, review of #3166: a row the server doesn't hold yet stops the window
// trimming, so an older page read then grows the thread 40 rows, and one read just before the
// row settles is trimmed away again. One rule: the page waits for the thread to settle.
describe("an older page at a full window with a row the server doesn't hold yet", () => {
  const sent = { ...msg(1000), id: "local-1-1", role: "user" as const };
  const streaming = { ...msg(1001), id: "streaming" };

  async function heldAt322() {
    const view = await setup([...range(680, 999), sent, streaming]);
    expect(view.hook.result.current.messages).toHaveLength(322);
    await act(async () => { await view.hook.result.current.paging.loadOlderMessages(); });
    expect(list).not.toHaveBeenCalled();
    expect(view.hook.result.current.paging.loadingOlder).toBe(true);
    return view;
  }

  /**
   * The page the held tap reads once the thread is trimmed back to 682..1001, the reader at the
   * top: the window keeps the page and the oldest rows, 642..961, "Load newer" below them.
   */
  function landsOnTrimmed(hook: Awaited<ReturnType<typeof heldAt322>>["hook"]) {
    expect(list).toHaveBeenCalledTimes(1);
    expect(list).toHaveBeenCalledWith("token", "chat-1", { limit: 40, before: id(682) });
    expect(hook.result.current.messages[0].id).toBe(id(642));
    expect(hook.result.current.messages.at(-1)?.id).toBe(id(961));
    expect(hook.result.current.messages).toHaveLength(320);
    expect(hook.result.current.paging.loadingOlder).toBe(false);
  }

  it("waits while the reply streams, and is read on the trimmed window once it is saved", async () => {
    const { hook } = await heldAt322();
    await act(async () => {
      hook.result.current.setMessages((prev) => [...prev.slice(0, -1), { ...streaming, content: "more" }]);
    });
    expect(list).not.toHaveBeenCalled();
    list.mockResolvedValueOnce({ messages: range(642, 681), has_more: true });
    await act(async () => { hook.result.current.setMessages((prev) => [...prev.slice(0, -1), msg(1001)]); });
    landsOnTrimmed(hook);
  });

  // Review of #3166, round 7: read by itself with the reader gone down to the reply, the page
  // took the place of the newest rows, the reply just saved among them. The hold just ends.
  it("ends without reading when the reader left the top, keeping the saved reply, and a tap reads", async () => {
    const { hook } = await heldAt322();
    await act(async () => { hook.result.current.paging.setOlderSeen(false); });
    await act(async () => { hook.result.current.setMessages((prev) => [...prev.slice(0, -1), msg(1001)]); });
    expect(list).not.toHaveBeenCalled();
    expect(hook.result.current.paging.loadingOlder).toBe(false);
    expect(hook.result.current.messages.at(-1)?.id).toBe(id(1001));
    expect(hook.result.current.paging.newerPage).toBeNull();
    // Scrolling back up reads nothing by itself; "Load earlier" is tapped again.
    await act(async () => { hook.result.current.paging.setOlderSeen(true); });
    expect(list).not.toHaveBeenCalled();
    list.mockResolvedValueOnce({ messages: range(642, 681), has_more: true });
    await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
    expect(list).toHaveBeenCalledWith("token", "chat-1", { limit: 40, before: id(682) });
  });

  // Review of #3166: the reader at the top, reading 680 on. The trim the save brings would take
  // their rows from under them (to 682..1001), and the held page bring them back above. The
  // oldest rows stay instead, and the page reads above what they read.
  it("keeps the rows a reader at the top is reading when the reply saves, and reads above them", async () => {
    const { hook } = await heldAt322();
    await act(async () => { hook.result.current.paging.setSeenRows({ oldest: id(680), newest: id(690) }); });
    list.mockResolvedValueOnce({ messages: range(640, 679), has_more: true });
    await act(async () => { hook.result.current.setMessages((prev) => [...prev.slice(0, -1), msg(1001)]); });
    expect(list).toHaveBeenCalledTimes(1);
    expect(list).toHaveBeenCalledWith("token", "chat-1", { limit: 40, before: id(680) });
    expect(hook.result.current.messages).toEqual(range(640, 959));
    expect(hook.result.current.paging.newerPage).not.toBeNull();
    expect(hook.result.current.paging.loadingOlder).toBe(false);
  });

  it("loads newer rows page by page after a failed read of the live end, where no row was missing", async () => {
    const { hook } = await setup([...range(680, 999), sent, streaming]);
    list.mockRejectedValueOnce(new Error("down"));
    await act(async () => { await hook.result.current.paging.jumpToLatest(); });
    await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
    await act(async () => { hook.result.current.paging.setSeenRows({ oldest: id(680), newest: id(690) }); });
    list.mockRejectedValueOnce(new Error("down")); // the older page: only the save cuts the newest rows
    await act(async () => { hook.result.current.setMessages((prev) => [...prev.slice(0, -1), msg(1001)]); });
    expect(hook.result.current.messages).toEqual(range(680, 999));
    list.mockResolvedValueOnce({ messages: range(1000, 1001), has_more: true, has_more_after: false });
    await act(async () => { await hook.result.current.paging.newerPage?.load(); });
    expect(list).toHaveBeenLastCalledWith("token", "chat-1", { limit: 40, after: id(999) });
  });

  // Review of #3166: with no older page in play, the live end keeps its newest rows wherever the
  // reader is: one at the top (live talk over the list, say) keeps the turn just saved.
  it("keeps the newest rows for a reader at the top when no older page is in play", async () => {
    const { hook } = await setup(range(680, 999));
    await act(async () => { hook.result.current.paging.setSeenRows({ oldest: id(680), newest: id(690) }); });
    await act(async () => { hook.result.current.setMessages((prev) => [...prev, msg(1000), msg(1001)]); });
    expect(hook.result.current.messages).toEqual(range(682, 1001));
    expect(hook.result.current.paging.newerPage).toBeNull();
    expect(hook.result.current.hasMoreOlder).toBe(true);
  });

  it("waits through a Stop for the reply's late save, then lands and stays", async () => {
    const { hook } = await heldAt322();
    // Stop: the turn is over, the partial reply is kept until the server's `done`.
    await act(async () => {
      hook.result.current.setMessages((prev) => [...prev.slice(0, -1), { ...streaming, id: "streamed-1" }]);
    });
    expect(list).not.toHaveBeenCalled();
    expect(hook.result.current.paging.loadingOlder).toBe(true);
    list.mockResolvedValueOnce({ messages: range(642, 681), has_more: true });
    await act(async () => { hook.result.current.setMessages((prev) => [...prev.slice(0, -1), msg(1001)]); });
    landsOnTrimmed(hook);
    // Nothing trims it away again.
    await act(async () => { hook.result.current.setMessages((prev) => [...prev]); });
    expect(hook.result.current.messages[0].id).toBe(id(642));
  });

  it("is read anyway when the rows stay unsettled past the wait, and the next tap goes at once", async () => {
    jest.useFakeTimers();
    try {
      const failedSend = { ...msg(1000), id: "local-1-1", role: "user" as const };
      const { hook } = await setup([...range(681, 999), failedSend]);
      await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
      expect(list).not.toHaveBeenCalled();
      expect(hook.result.current.paging.loadingOlder).toBe(true);

      list.mockResolvedValueOnce({ messages: range(641, 680), has_more: true });
      await act(async () => { await jest.advanceTimersByTimeAsync(HELD_PAGE_WAIT_MS); });
      expect(list).toHaveBeenCalledWith("token", "chat-1", { limit: 40, before: id(681) });
      expect(hook.result.current.messages).toHaveLength(360);
      expect(hook.result.current.messages.at(-1)).toBe(failedSend);
      expect(hook.result.current.paging.loadingOlder).toBe(false);

      list.mockResolvedValueOnce({ messages: range(601, 640), has_more: true });
      await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
      expect(list).toHaveBeenCalledTimes(2);
      expect(hook.result.current.messages).toHaveLength(400);
    } finally {
      jest.useRealTimers();
    }
  });

  it("gives up on a stalled row without reading when the reader left the top; a tap reads at once", async () => {
    jest.useFakeTimers();
    try {
      const failedSend = { ...msg(1000), id: "local-1-1", role: "user" as const };
      const { hook } = await setup([...range(681, 999), failedSend]);
      await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
      await act(async () => { hook.result.current.paging.setOlderSeen(false); });
      await act(async () => { await jest.advanceTimersByTimeAsync(HELD_PAGE_WAIT_MS); });
      expect(list).not.toHaveBeenCalled();
      expect(hook.result.current.paging.loadingOlder).toBe(false);

      list.mockResolvedValueOnce({ messages: range(641, 680), has_more: true });
      await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
      expect(list).toHaveBeenCalledTimes(1);
      expect(hook.result.current.messages).toHaveLength(360);
    } finally {
      jest.useRealTimers();
    }
  });

  // Review of #3166, round 5: the wait measures time with no change, and never runs while a
  // row is live, so a long reply or a picture stays held and only a stalled row is released.
  it.each([
    ["a reply that streams for a minute", "streaming"],
    ["a picture that takes a minute", IMAGE_GEN_PENDING_ASSISTANT_ID],
  ])("keeps waiting through %s", async (_name, liveId) => {
    jest.useFakeTimers();
    try {
      const { hook } = await setup([...range(680, 999), sent, { ...streaming, id: liveId }]);
      await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
      for (let second = 0; second < 60; second += 10) {
        await act(async () => { await jest.advanceTimersByTimeAsync(10_000); });
      }
      expect(list).not.toHaveBeenCalled();
      expect(hook.result.current.paging.loadingOlder).toBe(true);
    } finally {
      jest.useRealTimers();
    }
  });

  it.each([true, false])("keeps the chosen end after late persistence, returning to latest: %s", async (returned) => {
    jest.useFakeTimers();
    try {
      const { hook } = await setup([...range(680, 999), sent, streaming]);
      await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
      await act(async () => { await jest.advanceTimersByTimeAsync(30_000); });
      // Stop: the kept reply is not live; from here the wait counts.
      await act(async () => {
        hook.result.current.setMessages((prev) => [...prev.slice(0, -1), { ...streaming, id: "streamed-1" }]);
      });
      await act(async () => { await jest.advanceTimersByTimeAsync(HELD_PAGE_WAIT_MS - 1); });
      expect(list).not.toHaveBeenCalled();
      list.mockResolvedValueOnce({ messages: range(640, 679), has_more: true });
      await act(async () => { await jest.advanceTimersByTimeAsync(1); });
      expect(list).toHaveBeenCalledTimes(1);
      expect(hook.result.current.messages).toHaveLength(362);

      if (returned) await act(async () => { hook.result.current.paging.preferLatest(); });
      await act(async () => { hook.result.current.setMessages((prev) => [...prev.slice(0, -1), msg(1001)]); });
      if (returned) {
        expect(hook.result.current.messages.at(-1)?.id).toBe(id(1001));
        expect(hook.result.current.messages).toHaveLength(320);
        expect(hook.result.current.paging.newerPage).toBeNull();
        return;
      }
      expect(hook.result.current.messages).toEqual(range(640, 959));
      expect(hook.result.current.paging.newerPage).not.toBeNull();
      await act(async () => {
        hook.result.current.setMessages((prev) => [...prev.slice(0, -1), { ...streaming, id: "streaming" }]);
      });
      await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
      expect(list).toHaveBeenCalledTimes(1);
      expect(hook.result.current.paging.loadingOlder).toBe(true);
    } finally {
      jest.useRealTimers();
    }
  });

  // Review of #3166: scroll-to-bottom while the released page is still on its way; the page
  // landing after it must not bring back the older window and evict the reply.
  it("keeps the live end for a return to latest made while the older page was on its way", async () => {
    jest.useFakeTimers();
    try {
      const { hook } = await setup([...range(680, 999), sent, streaming]);
      await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
      await act(async () => {
        hook.result.current.setMessages((prev) => [...prev.slice(0, -1), { ...streaming, id: "streamed-1" }]);
      });
      let land: (page: { messages: ReturnType<typeof range>; has_more: boolean }) => void = () => {};
      list.mockReturnValueOnce(new Promise((resolve) => { land = resolve; }));
      await act(async () => { await jest.advanceTimersByTimeAsync(HELD_PAGE_WAIT_MS); });
      expect(list).toHaveBeenCalledTimes(1);
      await act(async () => { hook.result.current.paging.preferLatest(); });
      await act(async () => { land({ messages: range(640, 679), has_more: true }); });
      await act(async () => { hook.result.current.setMessages((prev) => [...prev.slice(0, -1), msg(1001)]); });
      expect(hook.result.current.messages.at(-1)?.id).toBe(id(1001));
      expect(hook.result.current.messages).toHaveLength(320);
      expect(hook.result.current.paging.newerPage).toBeNull();
    } finally {
      jest.useRealTimers();
    }
  });

  // Review of #3166: the reader went back down by a path that never calls preferLatest (by hand,
  // a retried picture or send, a regenerate), to the newest message or short of it: the late
  // save keeps the rows they are reading; one still reading the older page keeps it.
  it.each([
    ["still in the older page", 660, false],
    ["short of the newest message", 970, true],
    ["at the newest message", 999, true],
  ])("settles to the rows the reader is reading: %s", async (_name, newest, live) => {
    jest.useFakeTimers();
    try {
      const { hook } = await setup([...range(680, 999), sent, streaming]);
      await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
      await act(async () => {
        hook.result.current.setMessages((prev) => [...prev.slice(0, -1), { ...streaming, id: "streamed-1" }]);
      });
      list.mockResolvedValueOnce({ messages: range(640, 679), has_more: true });
      await act(async () => { await jest.advanceTimersByTimeAsync(HELD_PAGE_WAIT_MS); });
      expect(hook.result.current.messages).toHaveLength(362);
      await act(async () => { hook.result.current.paging.setSeenRows({ oldest: id(newest - 10), newest: id(newest) }); });
      await act(async () => { hook.result.current.setMessages((prev) => [...prev.slice(0, -1), msg(1001)]); });
      expect(hook.result.current.messages).toHaveLength(320);
      expect(hook.result.current.messages.at(-1)?.id).toBe(live ? id(1001) : id(959));
      expect(hook.result.current.paging.newerPage === null).toBe(live);
    } finally {
      jest.useRealTimers();
    }
  });

  // Review of #3166: on a saved thread an older page trims the other end at once; back at the
  // newest messages before it landed, by the button or by hand, the reader keeps them.
  it.each([
    ["the scroll-to-latest button", (paging: { preferLatest: () => void }) => paging.preferLatest()],
    ["scrolling down by hand", (paging: { setSeenRows: (rows: { oldest: string; newest: string }) => void }) =>
      paging.setSeenRows({ oldest: id(985), newest: id(995) })],
  ])("keeps the newest rows of a saved thread after %s while an older page was loading", async (_name, goBack) => {
    const { hook } = await setup(range(680, 999));
    let land: (page: { messages: Message[]; has_more: boolean }) => void = () => {};
    list.mockReturnValueOnce(new Promise((resolve) => { land = resolve; }));
    let loading!: Promise<void>;
    await act(async () => { loading = hook.result.current.paging.loadOlderMessages(); });
    await act(async () => { goBack(hook.result.current.paging as never); });
    // The oldest page of the chat: the server says nothing is older, but the page was cut away,
    // so "Load earlier" stays on for it.
    await act(async () => {
      land({ messages: range(640, 679), has_more: false });
      await loading;
    });
    expect(hook.result.current.messages).toEqual(range(680, 999));
    expect(hook.result.current.hasMoreOlder).toBe(true);
    expect(hook.result.current.paging.newerPage).toBeNull();
  });

  it("counts the wait again from each change to the unsettled rows", async () => {
    jest.useFakeTimers();
    try {
      const failedSend = { ...msg(1000), id: "local-1-1", role: "user" as const };
      const { hook } = await setup([...range(681, 999), failedSend]);
      await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
      await act(async () => { await jest.advanceTimersByTimeAsync(HELD_PAGE_WAIT_MS - 4_000); });
      // Sent again: other rows wait now, and the wait starts over.
      await act(async () => {
        hook.result.current.setMessages((prev) => [...prev.slice(0, -1), { ...failedSend, id: "local-2-1" }]);
      });
      await act(async () => { await jest.advanceTimersByTimeAsync(HELD_PAGE_WAIT_MS - 1); });
      expect(list).not.toHaveBeenCalled();
      list.mockResolvedValueOnce({ messages: range(641, 680), has_more: true });
      await act(async () => { await jest.advanceTimersByTimeAsync(1); });
      expect(list).toHaveBeenCalledTimes(1);
    } finally {
      jest.useRealTimers();
    }
  });

  // Review of #3166, round 6: a row the hold gave up on stays given up when a later turn comes
  // above it, so the button is never dead 12 s twice for one row.
  it("waits only for a later turn above a row it gave up on, not the 12 s again", async () => {
    jest.useFakeTimers();
    try {
      const failedSend = { ...msg(1000), id: "local-1-1", role: "user" as const };
      const { hook } = await setup([...range(681, 999), failedSend]);
      await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
      list.mockResolvedValueOnce({ messages: range(641, 680), has_more: true });
      await act(async () => { await jest.advanceTimersByTimeAsync(HELD_PAGE_WAIT_MS); });
      expect(list).toHaveBeenCalledTimes(1);

      // A later turn above it: held while its reply streams.
      const nextSend = { ...msg(1002), id: "local-2-1", role: "user" as const };
      await act(async () => { hook.result.current.setMessages((prev) => [...prev, nextSend, { ...msg(1003), id: "streaming" }]); });
      await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
      expect(list).toHaveBeenCalledTimes(1);
      expect(hook.result.current.paging.loadingOlder).toBe(true);

      // The turn is saved: read at once, the failed send still unsaved below it.
      list.mockResolvedValueOnce({ messages: range(601, 640), has_more: true });
      await act(async () => { hook.result.current.setMessages((prev) => [...prev.slice(0, -2), msg(1002), msg(1003)]); });
      expect(list).toHaveBeenCalledTimes(2);
      expect(hook.result.current.paging.loadingOlder).toBe(false);
      expect(hook.result.current.messages).toContain(failedSend);
    } finally {
      jest.useRealTimers();
    }
  });

  it("holds below a full window when the page would take the thread past it", async () => {
    const { hook } = await setup([...range(702, 999), sent, streaming]);
    expect(hook.result.current.messages).toHaveLength(300);
    await act(async () => { await hook.result.current.paging.loadOlderMessages(); });
    expect(list).not.toHaveBeenCalled();
    expect(hook.result.current.paging.loadingOlder).toBe(true);
  });

  it("is dropped by a window opened around a hit", async () => {
    const { hook } = await heldAt322();
    list.mockResolvedValueOnce({ messages: range(80, 119), has_more: true, has_more_after: true });
    await act(async () => { await hook.result.current.paging.openAround(id(100)); });
    expect(hook.result.current.paging.loadingOlder).toBe(false);
    expect(list).toHaveBeenCalledTimes(1);
  });

  // Review of #3166, round 6: the next chat's header is never left on "Loading earlier…" by
  // the last chat's read.
  it("clears an older read in flight when the view moves on", async () => {
    const { hook } = await setup(range(720, 999));
    let finish!: () => void;
    list.mockImplementationOnce(() => new Promise((resolve) => {
      finish = () => resolve({ messages: range(680, 719), has_more: true });
    }));
    let loading!: Promise<void>;
    await act(async () => { loading = hook.result.current.paging.loadOlderMessages(); });
    expect(hook.result.current.paging.loadingOlder).toBe(true);
    await act(async () => { hook.result.current.paging.resetPaging(); });
    expect(hook.result.current.paging.loadingOlder).toBe(false);
    await act(async () => { finish(); await loading; });
    expect(hook.result.current.paging.loadingOlder).toBe(false);
  });

  it("is dropped when the view moves on", async () => {
    const { hook } = await heldAt322();
    await act(async () => { hook.result.current.paging.resetPaging(); });
    expect(hook.result.current.paging.loadingOlder).toBe(false);
    await act(async () => { hook.result.current.setMessages((prev) => [...prev.slice(0, -1), msg(1001)]); });
    expect(list).not.toHaveBeenCalled();
  });
});
