import { act, fireEvent, render } from "@testing-library/react-native";
import { Alert } from "react-native";

import ArchivedChatsScreen from "@/features/account/screens/ArchivedChatsScreen";
import { forgetDeletedChat } from "@/features/chat/model/chatListCache";
import { ApiRequestError } from "@/lib/api/errorBody";
import { reportDisconnected, reportReconnected } from "@/lib/network/reconnectRefresh";

const mockListChats = jest.fn();
const mockDeleteChat = jest.fn();
const mockDestructive = jest.fn();

jest.mock("expo-router", () => {
  const React = jest.requireActual<typeof import("react")>("react");
  return {
    Redirect: () => null,
    useFocusEffect: (callback: () => void) => React.useEffect(callback, [callback]),
  };
});
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ token: "token" }),
}));
jest.mock("@/contexts/actionFeedbackCore", () => ({
  useActionFeedbackOptional: () => null,
}));
// The drawer's chat list cache, as its contract reads: the list, or the error.
const mockMoreArchived = jest.fn();
/** The cached list: undefined once an unarchive dropped it. */
let mockComplete: boolean | undefined;
let mockDropsAsItLands = false;
let mockListDroppedAfterRead = false;
let mockListChanged = () => {};
let mockCached: { archived?: object[]; archived_next_cursor?: string } | undefined;
// The shared FlashList double drops onEndReached; this one keeps it to call.
let mockEndReached: (() => void) | undefined;
jest.mock("@shopify/flash-list", () => {
  const React = jest.requireActual<typeof import("react")>("react");
  return {
    FlashList: (props: {
      data: unknown[];
      renderItem: (args: { item: unknown; index: number }) => React.ReactNode;
      keyExtractor: (item: unknown, index: number) => string;
      onEndReached?: () => void;
      ListHeaderComponent?: React.ReactElement;
      ListFooterComponent?: React.ReactElement;
    }) => {
      mockEndReached = props.onEndReached;
      return React.createElement(
        React.Fragment,
        null,
        props.ListHeaderComponent ?? null,
        ...props.data.map((item, index) =>
          React.createElement(
            React.Fragment,
            { key: props.keyExtractor(item, index) },
            props.renderItem({ item, index }),
          ),
        ),
        props.ListFooterComponent ?? null,
      );
    },
  };
});
jest.mock("@/features/chat/model/chatListCache", () => ({
  joinedNewestFirst: jest.requireActual("@/features/chat/model/listSections").joinedNewestFirst,
  invalidateChatListCache: jest.fn(),
  getCachedChatList: () => mockCached,
  allArchivedListed: () => mockComplete,
  subscribeChatList: (listener: () => void) => { mockListChanged = listener; return () => {}; },
  forgetDeletedChat: jest.fn(),
  // As the real one: the page is in the cached list when it answers.
  fetchMoreArchivedChats: async (...args: unknown[]) => {
    const grown = await mockMoreArchived(...args);
    if (grown) mockCached = mockDropsAsItLands ? undefined : grown;
    return grown;
  },
  fetchChatList: async (...args: unknown[]) => {
    try {
      const data = await mockListChats(...args);
      mockCached = data; // as the real one: the list read is the cached one
      if (mockListDroppedAfterRead) mockCached = undefined;
      mockListDroppedAfterRead = false;
      return { data, error: null };
    } catch (error) {
      return { data: null, error };
    }
  },
}));
let mockSession = 0;
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: () => mockSession,
  // The screen's token is the first session's.
  requireTokenSession: () => {
    if (mockSession) throw Object.assign(new Error("changed"), { name: "SessionChangedError" });
  },
}));
jest.mock("@/lib/api", () => ({
  api: {
    listChats: (...args: unknown[]) => mockListChats(...args),
    setArchive: jest.fn(),
    deleteChat: (...args: unknown[]) => mockDeleteChat(...args),
  },
}));
jest.mock("@/lib/haptics", () => ({
  ...jest.requireActual("@/lib/haptics"),
  notifyDestructive: (...args: unknown[]) => mockDestructive(...args),
}));
jest.mock("@/lib/theme/colors", () => ({
  ...jest.requireActual("@/lib/theme/colors"),
  useTheme: () => ({
    bg: "#fff",
    settingsSurface: "#eee",
    border: "#ddd",
    primary: "#00f",
    text: "#111",
    textSecondary: "#555",
    textTertiary: "#777",
    danger: "#f00",
    // A header button's colours (the row's Unarchive and Delete).
    control: "#eee",
    onMedia: "#fff",
    pressed: "#ddd",
  }),
}));

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

beforeEach(() => {
  mockSession = 0;
  mockCached = {};
  mockComplete = undefined;
  jest.clearAllMocks();
  mockListChats.mockReset();
  mockDeleteChat.mockReset();
  jest.spyOn(Alert, "alert").mockImplementation(() => {});
});
afterEach(() => jest.restoreAllMocks());

it("uses the settings skeleton only for the initial archived-chat load", async () => {
  const pending = deferred<{ archived: [] }>();
  mockListChats.mockReturnValueOnce(pending.promise);
  const ui = await render(<ArchivedChatsScreen />);

  expect(ui.getByTestId("settings-loading-skeleton")).toBeTruthy();
  expect(ui.queryByText("settings.archived_chats_empty")).toBeNull();

  await act(async () => {
    pending.resolve({ archived: [] });
  });
  expect(ui.queryByTestId("settings-loading-skeleton")).toBeNull();
  expect(ui.getByText("settings.archived_chats_empty")).toBeTruthy();
});

it("keeps archived-chat failures retryable instead of showing an empty state", async () => {
  mockListChats
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce({ archived: [] });
  const ui = await render(<ArchivedChatsScreen />);

  expect(ui.getByText("common.load_failed")).toBeTruthy();
  expect(ui.queryByText("settings.archived_chats_empty")).toBeNull();
  await fireEvent.press(ui.getByText("common.retry"));
  expect(mockListChats).toHaveBeenCalledTimes(2);
});

it("haptics only after confirmed archived-chat deletion succeeds", async () => {
  const chat = {
    id: "archived",
    title: "Archived chat",
    model: "free-chat",
    pinned: false,
    archived: true,
    created_at: "2026-01-01",
    updated_at: "2026-01-01",
  };
  const pending = deferred<void>();
  mockListChats.mockResolvedValue({ archived: [chat] });
  mockDeleteChat.mockReturnValue(pending.promise);
  const ui = await render(<ArchivedChatsScreen />);

  await fireEvent.press(ui.getByLabelText("chat.delete, Archived chat"));
  expect(mockDestructive).not.toHaveBeenCalled();
  const buttons = (Alert.alert as jest.Mock).mock.calls.at(-1)[2];
  const confirm = buttons.find(
    (button: { style?: string }) => button.style === "destructive",
  ).onPress;
  await act(() => { confirm(); });
  expect(mockDestructive).not.toHaveBeenCalled();

  await act(async () => { pending.resolve(); });
  expect(mockDestructive).toHaveBeenCalledTimes(1);
  // Only the deleted chat leaves the drawer and its cache; every other row stays shown.
  expect(forgetDeletedChat).toHaveBeenCalledWith("archived");
});

// A failed read under rows already shown said nothing (auth review, 2026-12-21): the rows stay,
// under a line saying they may be out of date.
it("says the list may be out of date when a later read fails, keeping the rows shown", async () => {
  jest.useFakeTimers();
  try {
    mockListChats
      .mockResolvedValueOnce({ archived: [{ id: "a1", title: "Chat a1", model: "free-chat", pinned: false, archived: true, created_at: "2026-01-01", updated_at: "2026-01-01" }] })
      .mockRejectedValue(new Error("offline"));
    const ui = await render(<ArchivedChatsScreen />);
    await act(async () => {});
    expect(ui.queryByText("settings.list_refresh_failed")).toBeNull();
    await act(async () => {
      jest.advanceTimersByTime(1000);
      reportDisconnected();
      reportReconnected();
      await jest.advanceTimersByTimeAsync(10_000);
    });
    expect(mockListChats).toHaveBeenCalledTimes(2);
    expect(ui.getByText("Chat a1")).toBeTruthy();
    expect(ui.getByText("settings.list_refresh_failed")).toBeTruthy();
  } finally {
    jest.useRealTimers();
  }
});

it("reads archived chats past the first page when the list end is reached", async () => {
  const row = (id: string) => ({
    id,
    title: `Chat ${id}`,
    model: "free-chat",
    pinned: false,
    archived: true,
    created_at: "2026-01-01",
    updated_at: "2026-01-01",
  });
  mockListChats.mockResolvedValue({ archived: [row("a1")], archived_next_cursor: "after-a1" });
  mockMoreArchived.mockResolvedValueOnce({ archived: [row("a1"), row("a2")] });
  const ui = await render(<ArchivedChatsScreen />);
  expect(ui.queryByText("Chat a2")).toBeNull();

  await act(async () => {
    mockEndReached?.();
  });
  expect(mockMoreArchived).toHaveBeenCalledWith("token");
  expect(ui.getByText("Chat a2")).toBeTruthy();
});

// A next page joins the rows and outdates nothing: a read on its way still lands, and is not
// made again (review of #3197).
it("lets a read on its way land when a next page joins the rows", async () => {
  jest.useFakeTimers();
  try {
    const row = (id: string) => ({
      id,
      title: `Chat ${id}`,
      model: "free-chat",
      pinned: false,
      archived: true,
      created_at: "2026-01-01",
      updated_at: "2026-01-01",
    });
    const reread = deferred<{ archived: ReturnType<typeof row>[] }>();
    mockListChats
      .mockResolvedValueOnce({ archived: [row("a1")], archived_next_cursor: "after-a1" })
      .mockReturnValueOnce(reread.promise);
    mockMoreArchived.mockResolvedValueOnce({ archived: [row("a1"), row("a2")] });
    const ui = await render(<ArchivedChatsScreen />);
    reportDisconnected();
    await act(async () => {
      reportReconnected();
      await jest.advanceTimersByTimeAsync(10_000);
    });
    expect(mockListChats).toHaveBeenCalledTimes(2);
    await act(async () => {
      mockEndReached?.();
    });
    await act(async () => {
      // fetchChatList preserves the page appended while the refresh was in flight.
      reread.resolve({ archived: [row("a3"), row("a1"), row("a2")] });
    });
    expect(ui.getByText("Chat a3")).toBeTruthy();
    expect(ui.getByText("Chat a2")).toBeTruthy();
    expect(mockListChats).toHaveBeenCalledTimes(2);
  } finally {
    jest.useRealTimers();
  }
});

it("shows each archived chat as one row with its date, Unarchive and Delete its own buttons", async () => {
  const { api } = jest.requireMock<{ api: { setArchive: jest.Mock } }>("@/lib/api");
  api.setArchive.mockResolvedValue(undefined);
  mockListChats.mockResolvedValue({
    archived: [
      {
        id: "trip",
        title: "Seattle weather forecast",
        model: "free-chat",
        pinned: false,
        archived: true,
        created_at: "2026-11-07T10:00:00Z",
        updated_at: "2026-11-07T10:00:00Z",
      },
    ],
  });
  const ui = await render(<ArchivedChatsScreen />);

  expect(ui.getByText("Seattle weather forecast")).toBeTruthy();
  expect(ui.getByText(/Nov \d+, 2026/)).toBeTruthy();
  // The actions are buttons named for the chat, not a subtitle and a second row.
  expect(ui.queryByText("chat.unarchive")).toBeNull();
  expect(ui.queryByText("chat.delete")).toBeNull();

  await fireEvent.press(ui.getByLabelText("chat.unarchive, Seattle weather forecast"));
  expect(api.setArchive).toHaveBeenCalledWith("token", "trip", false);
  expect(ui.getByText("settings.archived_chats_empty")).toBeTruthy();
});

// Review of #2621, round 2: one another device already deleted said "Could not delete this
// chat" (or the archive failure) and kept its row; the drawer and the header count it deleted.
it.each(["delete", "unarchive"] as const)("takes a chat already deleted elsewhere off on %s, with no failure", async (act_) => {
  const { api } = jest.requireMock<{ api: { setArchive: jest.Mock } }>("@/lib/api");
  const gone = new ApiRequestError(404, JSON.stringify({ detail: "Chat not found" }));
  api.setArchive.mockRejectedValue(gone);
  mockDeleteChat.mockRejectedValue(gone);
  mockListChats.mockResolvedValue({
    archived: [{
      id: "gone", title: "Deleted on laptop", model: "free-chat", pinned: false, archived: true,
      created_at: "2026-01-01", updated_at: "2026-01-01",
    }],
  });
  const ui = await render(<ArchivedChatsScreen />);
  if (act_ === "delete") {
    await fireEvent.press(ui.getByLabelText("chat.delete, Deleted on laptop"));
    const buttons = (Alert.alert as jest.Mock).mock.calls.at(-1)[2];
    await act(async () => { buttons.find((button: { style?: string }) => button.style === "destructive").onPress(); });
  } else {
    await act(async () => { await fireEvent.press(ui.getByLabelText("chat.unarchive, Deleted on laptop")); });
  }
  expect(ui.queryByText("Deleted on laptop")).toBeNull();
  expect(forgetDeletedChat).toHaveBeenCalledWith("gone");
  const shown = JSON.stringify((Alert.alert as jest.Mock).mock.calls);
  expect(shown).not.toContain("chat.delete_failed");
  expect(shown).not.toContain("chat.unarchive_failed");
});

// Review of #3145: a failed restore said "Couldn't archive this chat", and no test read the
// restore's own words.
it("says a restore that failed could not restore the chat, and keeps its row", async () => {
  const { api } = jest.requireMock<{ api: { setArchive: jest.Mock } }>("@/lib/api");
  api.setArchive.mockRejectedValueOnce(new ApiRequestError(500, JSON.stringify({ detail: "boom" })));
  mockListChats.mockResolvedValue({
    archived: [{
      id: "trip", title: "Seattle weather forecast", model: "free-chat", pinned: false, archived: true,
      created_at: "2026-01-01", updated_at: "2026-01-01",
    }],
  });
  const ui = await render(<ArchivedChatsScreen />);
  await act(async () => { await fireEvent.press(ui.getByLabelText("chat.unarchive, Seattle weather forecast")); });
  expect(ui.getByText("Seattle weather forecast")).toBeTruthy();
  const shown = JSON.stringify((Alert.alert as jest.Mock).mock.calls);
  expect(shown).toContain("chat.unarchive_failed");
  expect(shown).not.toContain("chat.archive_failed");
});

describe("past the first page", () => {
  const row = (id: string, updated_at = "2026-01-01") => ({ id, title: `Chat ${id}`, model: "free-chat",
    pinned: false, archived: true, created_at: "2026-01-01", updated_at });
  const atTheEnd = () => act(async () => { mockEndReached?.(); });

  it("shows a page being read, and joins it above an older chat already there", async () => {
    // Archived from the drawer while only the newest page was loaded.
    mockListChats.mockResolvedValue({ archived: [row("oct", "2026-10-02"), row("mar", "2026-03-02")], archived_next_cursor: "next" });
    const page = deferred<{ archived: ReturnType<typeof row>[] }>();
    mockMoreArchived.mockReturnValueOnce(page.promise);
    const ui = await render(<ArchivedChatsScreen />);
    expect(ui.queryByTestId("archived-loading-more")).toBeNull();
    await atTheEnd();
    expect(ui.getByTestId("archived-loading-more")).toBeTruthy();
    await act(async () => {
      page.resolve({ archived: [row("oct", "2026-10-02"), row("sep", "2026-09-02"), row("mar", "2026-03-02")] });
    });
    expect(ui.queryByTestId("archived-loading-more")).toBeNull();
    expect(ui.getAllByText(/^Chat (oct|sep|mar)$/).map((text) => text.props.children)).toEqual(["Chat oct", "Chat sep", "Chat mar"]);
  });

  it("shows the chat a re-read first page reaches when it is the last one", async () => {
    mockListChats.mockResolvedValueOnce({ archived: [row("a1")] });
    const ui = await render(<ArchivedChatsScreen />);
    mockCached = undefined; // an unarchive dropped the list
    mockListChats.mockResolvedValueOnce({ archived: [row("a1"), row("a51")] });
    mockMoreArchived.mockResolvedValue(null);
    await atTheEnd();
    expect(ui.getByText("Chat a51")).toBeTruthy();
  });

  it("shows no spinner under a whole list while it is read again", async () => {
    mockListChats.mockResolvedValueOnce({ archived: [row("a1")] });
    const ui = await render(<ArchivedChatsScreen />);
    mockCached = undefined; // an unarchive dropped the list
    const again = deferred<{ archived: ReturnType<typeof row>[] }>();
    mockListChats.mockReturnValueOnce(again.promise);
    await atTheEnd();
    expect(ui.queryByTestId("archived-loading-more")).toBeNull();
    await act(async () => { again.resolve({ archived: [row("a1")] }); });
    expect(ui.queryByTestId("archived-loading-more")).toBeNull();
  });

  it("shows the last chat when the drawer read the dropped list again first", async () => {
    mockListChats.mockResolvedValueOnce({ archived: [row("a1")] });
    const ui = await render(<ArchivedChatsScreen />);
    mockCached = { archived: [row("a1"), row("a51")] };
    mockMoreArchived.mockResolvedValue(null);
    await atTheEnd();
    expect(ui.getByText("Chat a51")).toBeTruthy();
  });

  it("adds nothing back from a page when an unarchive ends as it lands", async () => {
    mockListChats.mockResolvedValueOnce({ archived: [row("a1")] });
    const ui = await render(<ArchivedChatsScreen />);
    mockCached = { archived: [row("a1")], archived_next_cursor: "next" };
    // The page is in the list; the unarchive then drops it before the screen takes the page.
    mockDropsAsItLands = true;
    mockMoreArchived.mockResolvedValueOnce({ archived: [row("a1"), row("gone"), row("a2")] });
    mockListChats.mockResolvedValueOnce({ archived: [row("a1"), row("a2")] });
    await atTheEnd();
    mockDropsAsItLands = false;
    expect(ui.getByText("Chat a2")).toBeTruthy();
    expect(ui.queryByText("Chat gone")).toBeNull();
  });

  it("says when a page could not be read, and Retry reads it", async () => {
    mockListChats.mockResolvedValue({ archived: [row("a1")], archived_next_cursor: "next" });
    mockMoreArchived.mockRejectedValueOnce(new Error("offline"));
    const ui = await render(<ArchivedChatsScreen />);
    await atTheEnd();
    expect(ui.getByText("common.load_more_failed")).toBeTruthy();

    mockMoreArchived.mockResolvedValueOnce({ archived: [row("a1"), row("a2")] });
    await fireEvent.press(ui.getByText("common.retry"));
    expect(ui.getByText("Chat a2")).toBeTruthy();
    expect(ui.queryByText("common.load_more_failed")).toBeNull();
  });

  it("drops the failure when the list read again holds every chat", async () => {
    mockListChats.mockResolvedValue({ archived: [row("a1")], archived_next_cursor: "next" });
    mockMoreArchived.mockRejectedValueOnce(new Error("offline"));
    const ui = await render(<ArchivedChatsScreen />);
    await atTheEnd();
    expect(ui.getByText("common.load_more_failed")).toBeTruthy();
    mockComplete = true;
    await act(async () => { mockListChanged(); });
    expect(ui.queryByText("common.load_more_failed")).toBeNull();
    // An unarchive then drops the list: nothing failed since, nor does a read of it fail the page.
    mockComplete = undefined;
    await act(async () => { mockListChanged(); });
    expect(ui.queryByText("common.load_more_failed")).toBeNull();
    mockCached = undefined;
    mockListChats.mockRejectedValueOnce(new Error("offline"));
    await atTheEnd();
    expect(ui.queryByText("common.load_more_failed")).toBeNull();
  });

  it("reads on when another unarchive drops the list under its read", async () => {
    mockListChats.mockResolvedValueOnce({ archived: [row("a1")] });
    const ui = await render(<ArchivedChatsScreen />);
    mockCached = undefined;
    mockListChats.mockRejectedValueOnce(Object.assign(new Error("changed"), { name: "SessionChangedError" }));
    mockListChats.mockResolvedValueOnce({ archived: [row("a1"), row("a51")] });
    await atTheEnd();
    expect(ui.getByText("Chat a51")).toBeTruthy();
    expect(ui.queryByText("common.load_more_failed")).toBeNull();
    expect(ui.queryByTestId("archived-loading-more")).toBeNull();
  });

  it("ends quietly when the user signs out under its read", async () => {
    mockListChats.mockResolvedValueOnce({ archived: [row("a1")] });
    const ui = await render(<ArchivedChatsScreen />);
    mockCached = undefined;
    mockListChats.mockImplementationOnce(async () => { mockSession += 1; throw Object.assign(new Error("changed"), { name: "SessionChangedError" }); });
    await atTheEnd();
    expect(ui.queryByText("common.load_more_failed")).toBeNull();
    expect(ui.queryByTestId("archived-loading-more")).toBeNull();
  });

  it("stops, without reading for ever, when the user signs out under a page read", async () => {
    mockListChats.mockResolvedValueOnce({ archived: [row("a1")], archived_next_cursor: "next" });
    const ui = await render(<ArchivedChatsScreen />);
    const reads = mockListChats.mock.calls.length;
    mockMoreArchived.mockImplementationOnce(async () => { mockSession += 1; mockCached = undefined; return null; });
    await atTheEnd();
    expect(mockListChats.mock.calls.length).toBe(reads);
    expect(ui.queryByText("common.load_more_failed")).toBeNull();
    expect(ui.queryByTestId("archived-loading-more")).toBeNull();
  });

  it("adds nothing back from the first page read again when an unarchive ends as it lands", async () => {
    mockListChats.mockResolvedValueOnce({ archived: [row("a1")] });
    const ui = await render(<ArchivedChatsScreen />);
    mockCached = undefined;
    mockListChats
      .mockResolvedValueOnce({ archived: [row("a1"), row("gone"), row("a2")] })
      .mockResolvedValueOnce({ archived: [row("a1"), row("a2")] });
    mockListDroppedAfterRead = true;
    await atTheEnd();
    expect(ui.getByText("Chat a2")).toBeTruthy();
    expect(ui.queryByText("Chat gone")).toBeNull();
  });

  it("starts from the top when the list is dropped under a page read", async () => {
    mockListChats.mockResolvedValueOnce({ archived: [row("a1")] });
    const ui = await render(<ArchivedChatsScreen />);
    mockCached = { archived: [row("a1")], archived_next_cursor: "next" };
    mockMoreArchived.mockImplementationOnce(async () => { mockCached = undefined; return null; });
    mockListChats.mockImplementationOnce(async () => (mockCached = { archived: [row("a1"), row("a2")] }));
    await atTheEnd();
    expect(ui.getByText("Chat a2")).toBeTruthy();
  });

  it("shows the chat the drawer's re-read reached while a page was being read", async () => {
    mockListChats.mockResolvedValueOnce({ archived: [row("a1")] });
    const ui = await render(<ArchivedChatsScreen />);
    mockCached = { archived: [row("a1")], archived_next_cursor: "after-a1" };
    mockMoreArchived.mockImplementationOnce(async () => {
      mockCached = { archived: [row("a1"), row("a51")] }; // the whole list now
      return null;
    });
    await atTheEnd();
    expect(ui.getByText("Chat a51")).toBeTruthy();
    expect(ui.queryByTestId("archived-loading-more")).toBeNull();
  });

  it("reads on when the drawer's re-read added nothing and the list goes on", async () => {
    mockListChats.mockResolvedValueOnce({ archived: [row("a1")] });
    const ui = await render(<ArchivedChatsScreen />);
    mockCached = { archived: [row("a1")], archived_next_cursor: "after-a1" };
    mockMoreArchived
      .mockResolvedValueOnce(null)
      .mockResolvedValueOnce({ archived: [row("a1"), row("a2")] });
    await atTheEnd();
    expect(ui.getByText("Chat a2")).toBeTruthy();
  });

  it("reads on after an unarchive dropped the list, past the pages already shown", async () => {
    mockListChats.mockResolvedValue({ archived: [row("a1"), row("a2")] });
    const ui = await render(<ArchivedChatsScreen />);
    mockCached = undefined;
    mockListChats.mockResolvedValueOnce({ archived: [row("a1")], archived_next_cursor: "next" });
    mockMoreArchived
      .mockResolvedValueOnce({ archived: [row("a1"), row("a2")], archived_next_cursor: "next" })
      .mockResolvedValueOnce({ archived: [row("a1"), row("a2"), row("a3")] });
    await atTheEnd();
    expect(ui.getByText("Chat a3")).toBeTruthy();
    expect(mockMoreArchived).toHaveBeenCalledTimes(2);
  });
});
