import React from "react";
import { Text } from "react-native";
import { act, render } from "@testing-library/react-native";
import { useDrawerChatList } from "@/features/chat/drawer/useDrawerChatList";
import { useDrawerChatSelection } from "@/features/chat/drawer/useDrawerChatSelection";
import { api, type Chat, type ChatList } from "@/lib/api";
import {
  fetchChatList,
  fetchOlderChats,
  getCachedChat,
  getCachedChatList,
  invalidateChatListCache,
  subscribeChatList,
  noteChatListChanged,
  noteChatTitleMissing,
  seedChatListCacheForTest,
} from "@/features/chat/model/chatListCache";
import { readStoredChatList } from "@/features/chat/model/chatListFile";
import { CHAT_LIST_STALE_MS } from "@/features/chat/drawer/drawerChatList";
import { allChatsFromGroups, emptyChatList } from "@/features/chat/model/listSections";
import { patchChatGlobal, subscribeChatChanges } from "@/features/chat/drawer/drawer";
import { emitAppEvent } from "@/lib/appEvents";

let mockSession = 0;
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: () => mockSession,
  requireTokenSession: jest.fn(),
  SessionChangedError: class SessionChangedError extends Error {},
}));
jest.mock("@/lib/api", () => ({ api: { listChats: jest.fn(), listOlderChats: jest.fn(), listArchivedChats: jest.fn() } }));
// The read after an outage needs the screen's focus (requestCensus covers it).
/** The chat screen's focus: `mockFocus(false)` covers it (To-do, Settings), `mockFocus(true)` shows it again. */
const mockFocusEffects = new Set<() => void | (() => void)>();
let mockBlurs: (void | (() => void))[] = [];
function mockFocus(inView: boolean): void {
  if (inView) mockBlurs = [...mockFocusEffects].map((effect) => effect());
  else mockBlurs.forEach((blur) => blur?.());
}
jest.mock("expo-router", () => ({
  useFocusEffect: (effect: () => void | (() => void)) => {
    mockFocusEffects.add(effect);
  },
}));
jest.mock("@/features/chat/model/chatListFile", () => ({
  readStoredChatList: jest.fn(async () => null),
  writeStoredChatList: jest.fn(async () => undefined),
  clearStoredChatList: jest.fn(async () => undefined),
}));
// The signed-in account (per session) and its access token, which rotates hourly.
let mockToken: string | null = "token";
const mockGetToken = () => mockToken;
jest.mock("@/contexts/accountSession", () => ({
  useAccountSession: () => ({ account: mockToken ? `account:${mockSession}` : null, getToken: mockGetToken }),
}));
const mockIdle: (() => void)[] = [];
jest.mock("@/lib/scheduleIdle", () => ({
  scheduleIdleTask: (task: () => void) => { mockIdle.push(task); return jest.fn(); },
}));
// A return from the background, as the app's one AppState subscription reports it.
let mockForeground: (() => void) | null = null;
jest.mock("@/lib/foregroundRefresh", () => ({
  ...jest.requireActual("@/lib/foregroundRefresh"),
  useOnForeground: (refresh: () => void, enabled = true) => { mockForeground = enabled ? refresh : null; },
}));
const mockWarn = jest.fn();
jest.mock("@/lib/reportRecoverableError", () => ({
  reportRecoverableWarning: (_feedback: unknown, message: string) => mockWarn(message),
}));
const chat = { id: "old", title: "Original", model: "free-chat", pinned: false, updated_at: "2026-01-01T00:00:00Z", created_at: "2026-01-01T00:00:00Z" };
const initial = { ...emptyChatList(), older: [chat] };
let current: ReturnType<typeof useDrawerChatList>;
function Probe({ open = true }: { open?: boolean }) {
  const result = useDrawerChatList({ isDrawerOpen: open });
  React.useLayoutEffect(() => { current = result; });
  return <Text>{result.allChats.map((row) => row.title).join(",")}</Text>;
}
beforeEach(() => {
  mockFocusEffects.clear(); mockBlurs = [];
  jest.clearAllMocks(); mockSession = 0; mockToken = "token"; mockIdle.length = 0; invalidateChatListCache();
});

it("hides account A immediately and rejects its late read after account B signs in", async () => {
  let finish!: (value: ChatList) => void;
  (api.listChats as jest.Mock).mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const view = await render(<Probe />);
  mockSession++;
  (api.listChats as jest.Mock).mockResolvedValueOnce({ ...emptyChatList(), today: [{ ...chat, id: "b", title: "Account B" }] });
  mockToken = "b-token";
  await view.rerender(<Probe />);
  expect(current.allChats.map((row) => row.id)).toEqual(["b"]);
  await act(async () => { finish(initial); });
  expect(current.allChats.map((row) => row.id)).toEqual(["b"]);
  expect(current.error).toBe(false);
});

it("retains loaded rows through access-token refresh without another list request", async () => {
  seedChatListCacheForTest(initial);
  const view = await render(<Probe />);
  mockToken = "rotated-token";
  await view.rerender(<Probe />);
  expect(current.allChats).toEqual([chat]);
  expect(api.listChats).not.toHaveBeenCalled();
});

it("reconciles pin/rename edits over a stale refresh and broadcasts the same metadata", async () => {
  seedChatListCacheForTest(initial);
  await render(<Probe />);
  let finish!: (value: ChatList) => void;
  (api.listChats as jest.Mock).mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const changed = jest.fn();
  const unsubscribe = subscribeChatChanges(changed);
  let read!: Promise<void>;
  await act(async () => { read = current.handleRefresh(); });
  await act(async () => { patchChatGlobal(chat.id, { pinned: true, title: "Renamed" }); });
  await act(async () => { finish(initial); await read; });
  expect(current.groups.pinned[0]).toMatchObject({ id: "old", title: "Renamed", pinned: true });
  expect(current.groups.older).toEqual([]);
  expect(getCachedChatList()).toEqual(current.groups);
  expect(changed).toHaveBeenCalledWith(chat.id, { pinned: true, title: "Renamed" });
  unsubscribe();
});

it("preserves visible history and allows retry after a failed refresh", async () => {
  seedChatListCacheForTest(initial);
  await render(<Probe />);
  (api.listChats as jest.Mock).mockRejectedValueOnce(new Error("offline"));
  await act(async () => { await current.handleRefresh(); });
  expect(current.allChats).toEqual([chat]);
  expect(current.error).toBe(true);
  expect(current.refreshing).toBe(false);
  (api.listChats as jest.Mock).mockResolvedValueOnce(initial);
  await act(async () => { await current.handleRefresh(); });
  expect(current.error).toBe(false);
});

it.each([
  ["a server error", Object.assign(new Error("Request failed: 500"), { status: 500 }), ["common.refresh_failed"]],
  ["being offline", new TypeError("Network request failed"), []],
])("warns about %s only while older chats stay listed", async (_name, failure, warnings) => {
  seedChatListCacheForTest(initial);
  await render(<Probe />);
  (api.listChats as jest.Mock).mockRejectedValueOnce(failure);
  await act(async () => { await current.handleRefresh(); });
  expect(current.allChats).toEqual([chat]);
  expect(mockWarn.mock.calls.map(([message]) => message)).toEqual(warnings);
});

it("leaves a first failed load to the error state without a warning", async () => {
  (api.listChats as jest.Mock).mockRejectedValueOnce(Object.assign(new Error("Request failed: 500"), { status: 500 }));
  await render(<Probe />);
  await act(async () => { await Promise.resolve(); });
  expect(current.error).toBe(true);
  expect(mockWarn).not.toHaveBeenCalled();
});

it("does not paint a resolved response over an edit queued before the hook resumes", async () => {
  seedChatListCacheForTest(initial);
  await render(<Probe />);
  let finish!: (value: ChatList) => void;
  (api.listChats as jest.Mock).mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  let read!: Promise<void>;
  await act(async () => { read = current.handleRefresh(); });
  await act(async () => {
    finish(initial);
    await Promise.resolve();
    patchChatGlobal(chat.id, { title: "Newest edit" });
    await read;
  });
  expect(current.allChats[0].title).toBe("Newest edit");
  expect(getCachedChatList()).toEqual(current.groups);
});

it("paints the chats this account had last time while the list is read again", async () => {
  const encode = (value: unknown) => btoa(JSON.stringify(value)).replace(/=/g, "");
  const token = `${encode({ alg: "HS256" })}.${encode({ sub: "user-1" })}.signature`;
  const stored = { ...emptyChatList(), today: [{ ...chat, id: "stored", title: "From last time" }] };
  (readStoredChatList as jest.Mock).mockResolvedValueOnce(stored);
  let finish!: (value: ChatList) => void;
  (api.listChats as jest.Mock).mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  mockToken = token;
  await render(<Probe />);
  await act(async () => { await Promise.resolve(); });
  expect(readStoredChatList).toHaveBeenCalledWith("user-1");
  expect(current.allChats.map((row) => row.title)).toEqual(["From last time"]);
  expect(api.listChats).toHaveBeenCalledTimes(1);
  await act(async () => { finish(initial); });
  expect(current.allChats).toEqual([chat]);
});

it("reads the list on the next drawer open when the first read after a cold start failed", async () => {
  const encode = (value: unknown) => btoa(JSON.stringify(value)).replace(/=/g, "");
  const token = `${encode({ alg: "HS256" })}.${encode({ sub: "user-1" })}.signature`;
  const stored = { ...emptyChatList(), today: [{ ...chat, id: "stored", title: "From last time" }] };
  (readStoredChatList as jest.Mock).mockResolvedValueOnce(stored);
  (api.listChats as jest.Mock).mockRejectedValueOnce(new TypeError("Network request failed"));
  mockToken = token;
  const view = await render(<Probe open={false} />);
  await act(async () => { await Promise.resolve(); });
  expect(current.allChats.map((row) => row.title)).toEqual(["From last time"]);
  // The closed drawer's warm-up read fails: the list shown is still the one from disk.
  await act(async () => {
    mockIdle.splice(0).forEach((task) => task());
    for (let i = 0; i < 5; i++) await Promise.resolve();
  });
  expect(api.listChats).toHaveBeenCalledTimes(1);
  expect(current.allChats.map((row) => row.title)).toEqual(["From last time"]);
  const laptop = { ...emptyChatList(), today: [{ ...chat, id: "new", title: "Created on laptop" }] };
  (api.listChats as jest.Mock).mockResolvedValueOnce(laptop);
  await view.rerender(<Probe open />);
  await act(async () => { await Promise.resolve(); });
  expect(api.listChats).toHaveBeenCalledTimes(2);
  expect(current.allChats.map((row) => row.title)).toEqual(["Created on laptop"]);
});

describe("a chat started on another device", () => {
  const phone = { ...emptyChatList(), today: [{ ...chat, id: "phone", title: "Started on the phone" }], older: [chat] };
  const later = (ms: number) => jest.spyOn(Date, "now").mockReturnValue(Date.now() + ms);
  afterEach(() => {
    jest.restoreAllMocks();
  });

  // 2026-11-08 feature test: every open read the list again, ten GET /chats in one run,
  // nearly all 304. An open within the list's stale window (20 s) shows the rows held.
  it("is not read for again when the drawer opens with no chat changed within the stale window", async () => {
    seedChatListCacheForTest(initial);
    const view = await render(<Probe open={false} />);
    later(CHAT_LIST_STALE_MS - 1_000);
    for (let open = 0; open < 3; open += 1) {
      await act(async () => { await view.rerender(<Probe open />); });
      await act(async () => { await view.rerender(<Probe open={false} />); });
    }
    expect(api.listChats).not.toHaveBeenCalled();
    expect(current.allChats).toEqual([chat]);
  });

  // Pre-launch review 2026-11-27: past the stale window the drawer read nothing on open, and a
  // chat started on the laptop showed only after a pull or a return from the background.
  it("is read once behind the rows on the first open past the stale window, then not again", async () => {
    seedChatListCacheForTest(initial);
    const view = await render(<Probe open={false} />);
    later(10 * 60_000);
    (api.listChats as jest.Mock).mockResolvedValueOnce(phone);
    await act(async () => { await view.rerender(<Probe open />); });
    expect(api.listChats).toHaveBeenCalledTimes(1);
    // Behind the rows: no spinner over the chats shown.
    expect(current.loading).toBe(false);
    await act(async () => { await Promise.resolve(); });
    expect(current.allChats.map((row) => row.id)).toEqual(["phone", "old"]);
    for (let open = 0; open < 3; open += 1) {
      await act(async () => { await view.rerender(<Probe open={false} />); });
      await act(async () => { await view.rerender(<Probe open />); });
    }
    expect(api.listChats).toHaveBeenCalledTimes(1);
  });

  it("is read behind the rows on the open after this phone changed a chat, and not on the next", async () => {
    seedChatListCacheForTest(initial);
    const view = await render(<Probe open={false} />);
    let finish!: (value: ChatList) => void;
    (api.listChats as jest.Mock).mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    // A turn this phone finished, read at once (inside the 20 s a read stays fresh).
    noteChatListChanged();
    await act(async () => { await view.rerender(<Probe open />); });
    expect(api.listChats).toHaveBeenCalledTimes(1);
    expect(current.loading).toBe(false);
    expect(current.allChats).toEqual([chat]);
    await act(async () => { finish(phone); });
    expect(current.allChats.map((row) => row.id)).toEqual(["phone", "old"]);
    await act(async () => { await view.rerender(<Probe open={false} />); });
    await act(async () => { await view.rerender(<Probe open />); });
    expect(api.listChats).toHaveBeenCalledTimes(1);
  });

  // Review 2026-11-09: a read that ran before a late title was written counted the change as read,
  // and the row stayed "New chat".
  it("reads on each open while a new chat's title is missing, until its row has one", async () => {
    const untitled = { ...chat, id: "new", title: null };
    const titled = { ...untitled, title: "Late title" };
    seedChatListCacheForTest({ ...initial, today: [untitled] });
    // A read landing in the seed's own millisecond looks like no read (failedAt): half the runs.
    later(1_000);
    (api.listChats as jest.Mock)
      .mockResolvedValueOnce({ ...initial, today: [untitled] })
      .mockResolvedValueOnce({ ...initial, today: [titled] });
    const view = await render(<Probe open={false} />);
    noteChatTitleMissing("new");
    for (let open = 0; open < 4; open += 1) {
      await act(async () => { await view.rerender(<Probe open />); });
      await act(async () => { await view.rerender(<Probe open={false} />); });
      // Within the list's stale window: only the missing title reads it.
      later(4_000);
    }
    expect(api.listChats).toHaveBeenCalledTimes(2);
    expect(getCachedChat("new")?.title).toBe("Late title");
  });

  it("stops reading for a missing title after two minutes", async () => {
    const untitled = { ...chat, id: "new", title: null };
    seedChatListCacheForTest({ ...initial, today: [untitled] });
    (api.listChats as jest.Mock).mockResolvedValue({ ...initial, today: [untitled] });
    const view = await render(<Probe open={false} />);
    noteChatTitleMissing("new");
    await act(async () => { await view.rerender(<Probe open />); });
    await act(async () => { await view.rerender(<Probe open={false} />); });
    later(2 * 60_000 + 1);
    // The list is past its stale window: this open reads it once, as any open would.
    await act(async () => { await view.rerender(<Probe open />); });
    await act(async () => { await view.rerender(<Probe open={false} />); });
    expect(api.listChats).toHaveBeenCalledTimes(2);
    // The title still missing no longer reads it on each open.
    await act(async () => { await view.rerender(<Probe open />); });
    expect(api.listChats).toHaveBeenCalledTimes(2);
  });

  it.each([
    ["a title it received", () => patchChatGlobal("old", { title: "Renamed" })],
    ["a pin", () => current.patchChatInGroups("old", { pinned: true })],
    ["an archive", () => current.patchChatsInGroups([["old", { archived: true }]])],
  ])("is read again on the next open after %s", async (_name, change) => {
    seedChatListCacheForTest(initial);
    (api.listChats as jest.Mock).mockResolvedValue(initial);
    const view = await render(<Probe open={false} />);
    await act(async () => { change(); });
    await act(async () => { await view.rerender(<Probe open />); });
    await act(async () => { await view.rerender(<Probe open={false} />); });
    await act(async () => { await view.rerender(<Probe open />); });
    expect(api.listChats).toHaveBeenCalledTimes(1);
  });

  it("shows after a return from the background, with the drawer closed (Home's last chat)", async () => {
    seedChatListCacheForTest(initial);
    await render(<Probe open={false} />);
    (api.listChats as jest.Mock).mockResolvedValueOnce(phone);
    later(60_000);
    await act(async () => { mockForeground?.(); });
    expect(api.listChats).toHaveBeenCalledTimes(1);
    expect(getCachedChatList()?.today.map((row) => row.id)).toEqual(["phone"]);
  });

  // Network audit 2026-12-05: every return read the list with nothing showing it.
  it("is not read on a return under another screen, until the chat screen comes back", async () => {
    seedChatListCacheForTest(initial);
    await render(<Probe open={false} />);
    mockFocus(true);
    mockFocus(false);
    (api.listChats as jest.Mock).mockResolvedValueOnce(phone);
    later(60_000);
    await act(async () => { mockForeground?.(); });
    expect(api.listChats).not.toHaveBeenCalled();
    await act(async () => { mockFocus(true); });
    expect(api.listChats).toHaveBeenCalledTimes(1);
    expect(getCachedChatList()?.today.map((row) => row.id)).toEqual(["phone"]);
    // Back again with no return since reads nothing more.
    await act(async () => { mockFocus(false); });
    await act(async () => { mockFocus(true); });
    expect(api.listChats).toHaveBeenCalledTimes(1);
  });

  it("is not read again when the chat screen comes back after the drawer read it", async () => {
    seedChatListCacheForTest(initial);
    const view = await render(<Probe open={false} />);
    mockFocus(true);
    mockFocus(false);
    (api.listChats as jest.Mock).mockResolvedValue(phone);
    later(60_000);
    await act(async () => { mockForeground?.(); });
    await act(async () => { await view.rerender(<Probe open />); });
    await act(async () => { await Promise.resolve(); });
    expect(api.listChats).toHaveBeenCalledTimes(1);
    // Past the list's freshness: only the skip's own guard keeps the focus from reading again.
    later(90_000);
    await act(async () => { mockFocus(true); });
    expect(api.listChats).toHaveBeenCalledTimes(1);
  });

  // The re-read is the first page: it put the list back to it, under the user's thumb.
  it("keeps the older chats read below the first page", async () => {
    (api.listChats as jest.Mock).mockResolvedValue({ ...initial, next_cursor: "after-old" });
    (api.listOlderChats as jest.Mock).mockResolvedValueOnce({ ...emptyChatList(), older: [{ ...chat, id: "older", title: "Older", updated_at: "2025-12-31T00:00:00Z" }], next_cursor: null });
    const view = await render(<Probe />);
    await act(async () => {});
    await act(async () => { await current.loadOlderChats(); });
    await act(async () => { await view.rerender(<Probe open={false} />); });
    noteChatListChanged();
    await act(async () => { await view.rerender(<Probe open />); });
    expect(api.listChats).toHaveBeenCalledTimes(2);
    expect(current.allChats.map((row) => row.id)).toEqual(["old", "older"]);
    expect(current.hasOlderChats).toBe(false);
  });

  it("keeps the rows picked in selection mode", async () => {
    (api.listChats as jest.Mock).mockResolvedValue({ ...initial, next_cursor: "after-old" });
    (api.listOlderChats as jest.Mock).mockResolvedValueOnce({ ...emptyChatList(), older: [{ ...chat, id: "older", title: "Older", updated_at: "2025-12-31T00:00:00Z" }], next_cursor: null });
    let picked: ReturnType<typeof useDrawerChatSelection>;
    function SelectingProbe() {
      const list = useDrawerChatList({ isDrawerOpen: true });
      const selection = useDrawerChatSelection({
        token: mockToken, isDrawerOpen: true, listedChats: list.allChats, selectableChats: list.allChats,
      });
      React.useLayoutEffect(() => { current = list; picked = selection; });
      return null;
    }
    await render(<SelectingProbe />);
    await act(async () => {});
    await act(async () => { await current.loadOlderChats(); });
    await act(async () => { picked.enterSelectionMode("older"); });
    later(60_000);
    await act(async () => { mockForeground?.(); });
    expect(api.listChats).toHaveBeenCalledTimes(2);
    expect([...picked!.selectedIds]).toEqual(["older"]);
  });

  it("tries a failed read behind the rows again after 20 s, not on every open", async () => {
    seedChatListCacheForTest(initial);
    const view = await render(<Probe open={false} />);
    (api.listChats as jest.Mock).mockRejectedValue(new TypeError("Network request failed"));
    // Unread, the change stays: each open would read for it.
    noteChatListChanged();
    const now = Date.now();
    const at = (ms: number) => jest.spyOn(Date, "now").mockReturnValue(now + ms);
    const toggle = async () => {
      await act(async () => { await view.rerender(<Probe open />); });
      await act(async () => { await view.rerender(<Probe open={false} />); });
    };
    at(21_000);
    await toggle();
    at(30_000);
    await toggle();
    expect(api.listChats).toHaveBeenCalledTimes(1);
    at(42_000);
    await toggle();
    expect(api.listChats).toHaveBeenCalledTimes(2);
  });

  // A read nobody asked for warns of nothing: a return during a server error toasted with the drawer shut.
  it("keeps the rows and warns of nothing when a read behind them fails", async () => {
    seedChatListCacheForTest(initial);
    const view = await render(<Probe open={false} />);
    (api.listChats as jest.Mock).mockRejectedValue(Object.assign(new Error("Request failed: 500"), { status: 500 }));
    later(60_000);
    await act(async () => { mockForeground?.(); });
    await act(async () => { await view.rerender(<Probe open />); });
    expect(api.listChats).toHaveBeenCalled();
    expect(current.allChats).toEqual([chat]);
    expect(current.error).toBe(false);
    expect(mockWarn).not.toHaveBeenCalled();
  });
});

it("inserts a row with no title without telling anyone its title is gone", async () => {
  seedChatListCacheForTest(initial);
  await render(<Probe open={false} />);
  const changes: (Partial<Chat> | null)[] = [];
  const stop = subscribeChatChanges((_id, patch) => changes.push(patch));
  await act(async () => { current.insertChatInGroups({ ...chat, id: "new", title: null }); });
  stop();
  expect(changes).toHaveLength(1);
  expect(changes[0]).not.toHaveProperty("title");
});

it("reads older chats once at a time and appends them (CLAR-12)", async () => {
  (api.listChats as jest.Mock).mockResolvedValueOnce({ ...initial, next_cursor: "after-old" });
  let finish!: (value: ChatList) => void;
  (api.listOlderChats as jest.Mock).mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  await render(<Probe />);
  await act(async () => {});
  expect(current.hasOlderChats).toBe(true);
  let first!: Promise<void>;
  await act(async () => { first = current.loadOlderChats(); void current.loadOlderChats(); });
  expect(api.listOlderChats).toHaveBeenCalledTimes(1);
  await act(async () => { finish({ ...emptyChatList(), older: [{ ...chat, id: "older", title: "Older", updated_at: "2025-12-31T00:00:00Z" }], next_cursor: null }); await first; });
  expect(current.allChats.map((row) => row.id)).toEqual(["old", "older"]);
  expect(current.hasOlderChats).toBe(false);
});

it("keeps the chats shown and warns when an older page fails", async () => {
  (api.listChats as jest.Mock).mockResolvedValueOnce({ ...initial, next_cursor: "after-old" });
  (api.listOlderChats as jest.Mock).mockRejectedValueOnce(Object.assign(new Error("Server error"), { status: 500 }));
  await render(<Probe />);
  await act(async () => {});
  await act(async () => { await current.loadOlderChats(); });
  expect(current.allChats.map((row) => row.id)).toEqual(["old"]);
  expect(current.hasOlderChats).toBe(true);
  // A next page failed, no refresh: the toast says what the row under it says.
  expect(mockWarn.mock.calls).toEqual([["common.load_more_failed"]]);
});

describe("the archived section's Show more", () => {
  const archived = { ...chat, id: "arch", title: "Archived", archived: true };
  const withArchived = { ...initial, archived: [archived], archived_next_cursor: "after-arch" };

  it("drops a failed page's Retry when a pull to refresh reads the list again", async () => {
    (api.listChats as jest.Mock).mockResolvedValueOnce(withArchived);
    (api.listArchivedChats as jest.Mock).mockRejectedValueOnce(new TypeError("Network request failed"));
    await render(<Probe />);
    await act(async () => {});
    await act(async () => { await current.loadMoreArchivedChats(); });
    expect(current.archivedPaging).toBe("failed");

    (api.listChats as jest.Mock).mockResolvedValueOnce(withArchived);
    await act(async () => { await current.handleRefresh(); });
    expect(current.archivedPaging).toBe("idle");
  });

  it("leaves no spinner for the next account when the account changes while a page reads", async () => {
    (api.listChats as jest.Mock).mockResolvedValueOnce(withArchived);
    let finish!: (value: unknown) => void;
    (api.listArchivedChats as jest.Mock).mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const view = await render(<Probe />);
    await act(async () => {});
    let page!: Promise<void>;
    await act(async () => { page = current.loadMoreArchivedChats(); });
    expect(current.archivedPaging).toBe("loading");

    // Account B's own list is still reading: only the switch itself can clear the spinner.
    mockSession++;
    mockToken = "b-token";
    (api.listChats as jest.Mock).mockReturnValueOnce(new Promise(() => {}));
    await view.rerender(<Probe />);
    expect(current.archivedPaging).toBe("idle");
    await act(async () => { finish({ items: [], next_cursor: null }); await page; });
    expect(current.archivedPaging).toBe("idle");
  });

  it("keeps a Show more's spinner through a fresh list read behind it, and sends it once", async () => {
    (api.listChats as jest.Mock).mockResolvedValueOnce(withArchived);
    let finish!: (value: unknown) => void;
    (api.listArchivedChats as jest.Mock).mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    await render(<Probe />);
    await act(async () => {});
    let page!: Promise<void>;
    await act(async () => { page = current.loadMoreArchivedChats(); });

    (api.listChats as jest.Mock).mockResolvedValueOnce(withArchived);
    await act(async () => { await current.load(true, true); });
    expect(current.archivedPaging).toBe("loading");
    await act(async () => { void current.loadMoreArchivedChats(); });
    expect(api.listArchivedChats).toHaveBeenCalledTimes(1);

    await act(async () => { finish({ items: [], next_cursor: null }); await page; });
    expect(current.archivedPaging).toBe("idle");
  });
});

it("ends on Retry, not an empty list, when every chat shown was archived and the next page fails", async () => {
  // Select all, then Archive: the dated sections are empty while a page of them remains.
  const listed = { ...emptyChatList(), older: [chat], next_cursor: "after-old" };
  (api.listChats as jest.Mock).mockResolvedValueOnce(listed);
  (api.listOlderChats as jest.Mock).mockRejectedValueOnce(new TypeError("Network request failed"));
  await render(<Probe />);
  await act(async () => {});
  await act(async () => { current.patchChatsInGroups([["old", { archived: true }]]); });
  expect(current.allChats).toEqual([]);

  await act(async () => { await current.loadOlderChats(); });
  expect(current.olderPaging).toBe("failed");
  expect(current.hasOlderChats).toBe(true);

  // Retry reads the page again; the chats it holds show.
  (api.listOlderChats as jest.Mock).mockResolvedValueOnce({ ...emptyChatList(), older: [{ ...chat, id: "older", title: "Older", updated_at: "2025-12-31T00:00:00Z" }], next_cursor: null });
  await act(async () => { await current.loadOlderChats(); });
  expect(current.olderPaging).toBe("idle");
  expect(current.allChats.map((row) => row.id)).toEqual(["older"]);
});

it.each([0, 1, 2, 3, 4, 5])("shows no chat whose delete ends as its page lands (step %i)", async (at) => {
  (api.listChats as jest.Mock).mockResolvedValueOnce({ ...emptyChatList(), today: [chat], next_cursor: "more" });
  await fetchChatList("token", { force: true });
  await render(<Probe />);
  let land!: (page: ChatList) => void;
  const answer = new Promise<ChatList>((resolve) => { land = resolve; });
  (api.listOlderChats as jest.Mock).mockReturnValueOnce(answer);
  await act(async () => {
    void current.loadOlderChats();
    void answer.then(async () => {
      for (let step = 0; step < at; step += 1) await Promise.resolve();
      current.removeChatFromGroupsById("gone");
    });
    land({ ...emptyChatList(), older: [{ ...chat, id: "gone", updated_at: "2025-12-31T00:00:00Z" }], next_cursor: null });
  });
  expect(current.allChats.map((row) => row.id)).toEqual([chat.id]);
});

it("shows no page of a list dropped as the page lands in it", async () => {
  (api.listChats as jest.Mock).mockResolvedValueOnce({ ...emptyChatList(), today: [chat], next_cursor: "more" });
  await fetchChatList("token", { force: true });
  await render(<Probe />);
  (api.listChats as jest.Mock).mockReturnValue(new Promise(() => {})); // the list read again: still out
  const stop = subscribeChatList(() => {
    if (getCachedChatList()?.older.length) void invalidateChatListCache();
  });
  (api.listOlderChats as jest.Mock).mockResolvedValueOnce(
    { ...emptyChatList(), older: [{ ...chat, id: "paged", updated_at: "2025-12-31T00:00:00Z" }], next_cursor: null });
  await act(async () => { await current.loadOlderChats(); });
  stop();
  expect(getCachedChatList()).toBeUndefined();
  expect(current.allChats.map((row) => row.id)).toEqual([chat.id]);
});

it("keeps every chat when one is added after the list was dropped, and reads it again on the next open", async () => {
  // iOS Simulator, 2026-11-07: after an unarchive in Settings dropped the cached list, a new
  // chat built the list from empty and the drawer showed only the chats touched since.
  (api.listChats as jest.Mock).mockResolvedValueOnce(initial);
  const view = await render(<Probe />);
  expect(current.allChats.map((row) => row.id)).toEqual(["old"]);
  // Settings opens over a closed drawer.
  await view.rerender(<Probe open={false} />);
  await act(async () => { await invalidateChatListCache(); });
  await act(async () => {
    current.insertChatInGroups({ ...chat, id: "new", title: "New one", updated_at: "2026-11-07T00:00:00Z" });
  });
  expect(current.allChats.map((row) => row.id).sort()).toEqual(["new", "old"]);
  (api.listChats as jest.Mock).mockResolvedValueOnce({ ...initial, today: [{ ...chat, id: "new", title: "New one" }] });
  await view.rerender(<Probe open={false} />);
  await act(async () => { await view.rerender(<Probe open />); });
  expect(api.listChats).toHaveBeenCalledTimes(2);
});

describe("after a Settings change took away the chats shown", () => {
  // Review of the fix above: an edit seeded the dropped list from the rows shown, so a late
  // title or a new chat after Delete all brought the deleted chats back.
  async function dropAfterRead() {
    (api.listChats as jest.Mock).mockResolvedValueOnce(initial);
    const view = await render(<Probe />);
    expect(current.allChats.map((row) => row.id)).toEqual(["old"]);
    // Settings opens over a closed drawer.
    await view.rerender(<Probe open={false} />);
    await act(async () => { await invalidateChatListCache({ rowsRemoved: true }); });
    expect(current.allChats).toEqual([]);
    return view;
  }
  const deletedAnywhere = () =>
    [...allChatsFromGroups(current.groups), ...allChatsFromGroups(getCachedChatList() ?? emptyChatList())]
      .some((row) => row.id === "old") || getCachedChat("old") !== undefined;

  it("lists only a chat made after Delete all, in the cache and in the drawer", async () => {
    const view = await dropAfterRead();
    const made = { ...chat, id: "new", title: "New one", updated_at: "2026-11-07T00:00:00Z" };
    await act(async () => { current.insertChatInGroups(made); });
    expect(current.allChats.map((row) => row.id)).toEqual(["new"]);
    expect(getCachedChatList()).toBeUndefined();
    expect(deletedAnywhere()).toBe(false);
    (api.listChats as jest.Mock).mockResolvedValueOnce({ ...emptyChatList(), today: [made] });
    await act(async () => { await view.rerender(<Probe open />); });
    expect(api.listChats).toHaveBeenCalledTimes(2);
    expect(current.allChats.map((row) => row.id)).toEqual(["new"]);
    expect(allChatsFromGroups(getCachedChatList()!).map((row) => row.id)).toEqual(["new"]);
    expect(deletedAnywhere()).toBe(false);
  });

  it("keeps an archived chat off the list when its title lands after Archive all", async () => {
    const view = await dropAfterRead();
    await act(async () => { current.patchChatInGroups("old", { title: "Late title" }); });
    expect(current.allChats).toEqual([]);
    expect(getCachedChatList()).toBeUndefined();
    (api.listChats as jest.Mock).mockResolvedValueOnce({
      ...emptyChatList(), archived: [{ ...chat, archived: true, title: "Late title" }],
    });
    await act(async () => { await view.rerender(<Probe open />); });
    expect(current.allChats).toEqual([]);
    expect(current.groups.archived.map((row) => row.id)).toEqual(["old"]);
  });

  it("shows none of the deleted chats when the read after Delete all fails offline", async () => {
    const view = await dropAfterRead();
    await act(async () => { current.patchChatInGroups("old", { title: "Late title" }); });
    (api.listChats as jest.Mock).mockRejectedValueOnce(new TypeError("Network request failed"));
    await act(async () => { await view.rerender(<Probe open />); });
    expect(api.listChats).toHaveBeenCalledTimes(2);
    expect(current.allChats).toEqual([]);
    expect(current.error).toBe(true);
    expect(getCachedChatList()).toBeUndefined();
    expect(deletedAnywhere()).toBe(false);
  });
});

describe("after Settings dropped the list", () => {
  const idle = async () => {
    mockIdle.splice(0).forEach((task) => task());
    for (let i = 0; i < 5; i++) await Promise.resolve();
  };
  const made = { ...chat, id: "new", title: null, updated_at: "2026-11-07T00:00:00Z" };
  async function readThenClose(list: ChatList = initial) {
    (api.listChats as jest.Mock).mockResolvedValueOnce(list);
    const view = await render(<Probe />);
    await view.rerender(<Probe open={false} />);
    return view;
  }

  it("reads it again in the background, so Home's last chat comes back without the drawer", async () => {
    // Review: after an unarchive nothing read the list until the drawer opened, and Home's
    // last chat card (it reads the cached list) stayed hidden.
    const view = await readThenClose();
    await act(async () => { await invalidateChatListCache(); });
    expect(getCachedChatList()).toBeUndefined();
    expect(current.allChats.map((row) => row.id)).toEqual(["old"]);
    (api.listChats as jest.Mock).mockResolvedValueOnce({ ...initial, today: [{ ...chat, id: "back" }] });
    await act(idle);
    expect(api.listChats).toHaveBeenCalledTimes(2);
    expect(allChatsFromGroups(getCachedChatList()!).map((row) => row.id).sort()).toEqual(["back", "old"]);
    expect(current.allChats.map((row) => row.id).sort()).toEqual(["back", "old"]);
    await act(async () => { await view.rerender(<Probe open />); });
    expect(api.listChats).toHaveBeenCalledTimes(2);
  });

  it("reads it again at once while the drawer is open", async () => {
    (api.listChats as jest.Mock).mockResolvedValueOnce(initial);
    await render(<Probe />);
    let finish!: (value: ChatList) => void;
    (api.listChats as jest.Mock).mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    await act(async () => { await invalidateChatListCache({ rowsRemoved: true }); });
    expect(api.listChats).toHaveBeenCalledTimes(2);
    expect(current.loading).toBe(true);
    expect(current.allChats).toEqual([]);
    await act(async () => { finish({ ...emptyChatList(), today: [{ ...chat, id: "kept" }] }); });
    expect(current.loading).toBe(false);
    expect(current.allChats.map((row) => row.id)).toEqual(["kept"]);
  });

  it("ends the spinner of a drawer read the background read after Delete all overtook", async () => {
    // Review: the overtaken read returned without ending its spinner, so with no chat left the
    // drawer showed its skeleton, never the empty list, until a pull to refresh.
    let slow!: (value: ChatList) => void;
    (api.listChats as jest.Mock).mockReturnValueOnce(new Promise((resolve) => { slow = resolve; }));
    const view = await render(<Probe />);
    expect(current.loading).toBe(true);
    await view.rerender(<Probe open={false} />);
    await act(async () => { await invalidateChatListCache({ rowsRemoved: true }); });
    (api.listChats as jest.Mock).mockResolvedValueOnce(emptyChatList());
    await act(idle);
    expect(api.listChats).toHaveBeenCalledTimes(2);
    await act(async () => { slow(initial); });
    expect(current.loading).toBe(false);
    expect(current.error).toBe(false);
    expect(current.allChats).toEqual([]);
    await act(async () => { await view.rerender(<Probe open />); });
    expect(api.listChats).toHaveBeenCalledTimes(2);
    expect(current.loading).toBe(false);
    expect(current.allChats).toEqual([]);
  });

  it("keeps both of two edits made in one tick on the rows shown", async () => {
    await readThenClose();
    await act(async () => { await invalidateChatListCache(); });
    await act(async () => {
      current.insertChatInGroups(made);
      current.patchChatInGroups("new", { title: "Named at once" });
    });
    expect(getCachedChatList()).toBeUndefined();
    expect(current.allChats.map((row) => [row.id, row.title])).toEqual([["new", "Named at once"], ["old", "Original"]]);
  });

  it("drops only the archived chat deleted in Settings, and keeps every other row", async () => {
    const archived = { ...chat, id: "gone", archived: true, title: "Archived" };
    await readThenClose({ ...initial, archived: [archived, { ...archived, id: "stays" }] });
    // ArchivedChatsScreen: the one chat, then a drop that keeps the rows.
    await act(async () => {
      emitAppEvent("chatsDeleted", { chatIds: ["gone"] });
      await invalidateChatListCache();
    });
    expect(current.allChats.map((row) => row.id)).toEqual(["old"]);
    expect(current.groups.archived.map((row) => row.id)).toEqual(["stays"]);
    expect(getCachedChat("gone")).toBeUndefined();
  });
});

describe("editing many chats at once (audit MX-5)", () => {
  const pinned = { ...chat, id: "pinned", title: "Pinned", pinned: true };
  const other = { ...chat, id: "other", title: "Other", updated_at: "2026-01-02T00:00:00Z" };
  const listed = { ...emptyChatList(), pinned: [pinned], older: [other, chat] };

  it("archives two chats, one pinned, in one edit and tells each chat's listeners", async () => {
    seedChatListCacheForTest(listed);
    await render(<Probe open={false} />);
    const changes: [string, unknown][] = [];
    const stopChanges = subscribeChatChanges((chatId, patch) => { changes.push([chatId, patch]); });
    let edits = 0;
    const stopList = subscribeChatList(() => { edits += 1; });
    await act(async () => { current.patchChatsInGroups([["pinned", { archived: true }], ["old", { archived: true }]]); });
    stopChanges();
    stopList();
    const list = getCachedChatList()!;
    expect(list.pinned).toEqual([]);
    expect(list.older.map((row) => row.id)).toEqual(["other"]);
    expect(list.archived.map((row) => [row.id, row.archived, row.pinned])).toEqual([
      ["pinned", true, false],
      ["old", true, false],
    ]);
    expect(changes).toEqual([
      ["pinned", { archived: true, pinned: false }],
      ["old", { archived: true, pinned: false }],
    ]);
    expect(edits).toBe(1);
  });

  it("removes and puts back chats in one edit each", async () => {
    seedChatListCacheForTest(listed);
    await render(<Probe open={false} />);
    let edits = 0;
    const stopList = subscribeChatList(() => { edits += 1; });
    await act(async () => { current.removeChatsFromGroupsById(["pinned", "old"]); });
    expect(edits).toBe(1);
    expect(allChatsFromGroups(getCachedChatList()!).map((row) => row.id)).toEqual(["other"]);
    await act(async () => { current.insertChatsInGroups([pinned, chat]); });
    expect(edits).toBe(2);
    stopList();
    const list = getCachedChatList()!;
    expect(list.pinned.map((row) => row.id)).toEqual(["pinned"]);
    expect(list.older.map((row) => row.id)).toEqual(["other", "old"]);
  });
});

// Review of #3168: the cut to 1,000 loaded chats is decided as the read lands, and never moves
// the rows the drawer's list shows (it stays mounted, scroll and all, when the drawer closes).
describe("the cut of older pages a re-read makes", () => {
  // Newest first, a minute apart: the drawer regroups rows by their dates, in that order.
  const row = (n: number) => {
    const at = new Date(Date.UTC(2026, 0, 1) - n * 60_000).toISOString();
    return { ...chat, id: `c${n}`, title: `c${n}`, updated_at: at, created_at: at };
  };
  const page = (from: number) => Array.from({ length: 200 }, (_, i) => row(from + i));
  const listChats = api.listChats as jest.Mock;
  const listOlderChats = api.listOlderChats as jest.Mock;
  /** The first page and five older ones: 1,200 dated chats, read to the end. */
  async function readTo1200(): Promise<void> {
    listChats.mockResolvedValueOnce({ ...emptyChatList(), today: page(0), next_cursor: "p200" });
    await fetchChatList("token");
    for (const from of [200, 400, 600, 800, 1000]) {
      listOlderChats.mockResolvedValueOnce({ ...emptyChatList(), older: page(from), next_cursor: from === 1000 ? null : `p${from + 200}` });
      await fetchOlderChats("token");
    }
  }
  const dated = () => { const list = getCachedChatList()!; return list.today.length + list.older.length; };
  function deferredList() {
    let land!: () => void;
    listChats.mockReturnValueOnce(new Promise((resolve) => {
      land = () => resolve({ ...emptyChatList(), today: page(0), next_cursor: "p200" });
    }));
    return () => land();
  }

  it("cuts with the drawer closed and the list at its top", async () => {
    await readTo1200();
    await render(<Probe open={false} />);
    listChats.mockResolvedValueOnce({ ...emptyChatList(), today: page(0), next_cursor: "p200" });
    await act(async () => { await current.load(true, true); });
    expect(dated()).toBe(1000);
    expect(getCachedChatList()?.next_cursor).toBe("p1000");
  });

  it("keeps every page with the drawer open", async () => {
    await readTo1200();
    await render(<Probe open />);
    listChats.mockResolvedValueOnce({ ...emptyChatList(), today: page(0), next_cursor: "p200" });
    await act(async () => { await current.load(true, true); });
    expect(dated()).toBe(1200);
    expect(getCachedChatList()?.next_cursor).toBeNull();
  });

  it("keeps every page when the drawer opens while the read runs", async () => {
    await readTo1200();
    const view = await render(<Probe open={false} />);
    const land = deferredList();
    let read!: Promise<void>;
    await act(async () => { read = current.load(true, true); });
    await view.rerender(<Probe open />);
    await act(async () => { land(); await read; });
    expect(dated()).toBe(1200);
  });

  it("keeps the rows the closed drawer's list was scrolled to", async () => {
    await readTo1200();
    await render(<Probe open={false} />);
    current.noteListView({ lastDated: "c1050", atEnd: false });
    listChats.mockResolvedValueOnce({ ...emptyChatList(), today: page(0), next_cursor: "p200" });
    await act(async () => { await current.load(true, true); });
    expect(dated()).toBe(1200);
    current.noteListView({ lastDated: null, atEnd: true });
    listChats.mockResolvedValueOnce({ ...emptyChatList(), today: page(0), next_cursor: "p200" });
    await act(async () => { await current.load(true, true); });
    expect(dated()).toBe(1200);
    // Scrolled above the cut: the pages below it go.
    current.noteListView({ lastDated: "c500", atEnd: false });
    listChats.mockResolvedValueOnce({ ...emptyChatList(), today: page(0), next_cursor: "p200" });
    await act(async () => { await current.load(true, true); });
    expect(dated()).toBe(1000);
  });
});
