import { getSessionGeneration } from "@/lib/auth/session";
import { emitAppEvent } from "@/lib/appEvents";
import { api } from "@/lib/api";
import {
  fetchGalleryPage,
  fetchGalleryNextPage,
  getCachedGalleryPage,
  invalidateGalleryCache,
  isGalleryPageFresh,
  prefetchGallery,
  removeCachedGalleryItem,
  seedGalleryPageForTest,
} from "@/features/attachments/model/galleryListCache";
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: jest.fn(() => 0),
  requireTokenSession: jest.fn(),
  SessionChangedError: class SessionChangedError extends Error {},
}));
beforeEach(() => { (getSessionGeneration as jest.Mock).mockReturnValue(0); });

// Two rows are a full page here.
jest.mock("@/features/attachments/model/gallery", () => ({
  ...jest.requireActual("@/features/attachments/model/gallery"), GALLERY_PAGE_SIZE: 2,
}));

jest.mock("@/lib/api", () => ({
  api: {
    listAttachments: jest.fn(),
  },
}));

const listAttachments = api.listAttachments as jest.Mock;

const sample = {
  items: [
    {
      id: "a",
      content_type: "image/png",
      size_bytes: 12,
      download_url: "/attachments/a/file",
      source: "upload" as const,
      created_at: "2026-01-01T00:00:00.000Z",
    },
  ],
  hasMore: false,
};

describe("galleryListCache", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    invalidateGalleryCache();
  });

  it.each([
    ["chats are deleted", () => emitAppEvent("chatsDeleted", { chatIds: ["chat-1"] })],
    ["a picture is saved into a chat", () => emitAppEvent("attachmentAdded", { chatId: "chat-1" })],
  ])("reads again when %s elsewhere (ARCH-10)", (_, announce) => {
    seedGalleryPageForTest("all", "", sample);
    announce();
    expect(isGalleryPageFresh("all", "")).toBe(false);
  });

  it("returns a fresh page without refetching", async () => {
    seedGalleryPageForTest("all", "", sample);
    expect(isGalleryPageFresh("all", "")).toBe(true);
    expect(getCachedGalleryPage("all", "")).toEqual(sample);

    const result = await fetchGalleryPage("token", "all", "");
    expect(result).toEqual({ data: sample, error: null });
    expect(listAttachments).not.toHaveBeenCalled();
  });

  describe("a first page read again over pages read below it", () => {
    const row = (id: string) => ({ ...sample.items[0]!, id });
    const ids = () => getCachedGalleryPage("all", "")?.items.map((item) => item.id);
    /** Read long ago: past its freshness, as when the connection comes back. */
    const seed = (rows: string[]) => {
      const now = jest.spyOn(Date, "now").mockReturnValue(0);
      seedGalleryPageForTest("all", "", { items: rows.map(row), hasMore: true }, `after-${rows.at(-1)}`);
      now.mockRestore();
    };
    const reread = (rows: string[], next_cursor: string | null) => {
      listAttachments.mockResolvedValueOnce({ items: rows.map(row), next_cursor });
      return fetchGalleryPage("token", "all", "");
    };

    it("keeps them, and reads on from their end", async () => {
      seed(["a", "b", "c", "d"]);
      await reread(["new", "a", "b"], "after-b");
      expect(ids()).toEqual(["new", "a", "b", "c", "d"]);

      listAttachments.mockResolvedValueOnce({ items: [row("e")], next_cursor: null });
      await fetchGalleryNextPage("token", "all", "");
      expect(listAttachments).toHaveBeenLastCalledWith("token", expect.objectContaining({ cursor: "after-d" }));
      expect(ids()).toEqual(["new", "a", "b", "c", "d", "e"]);
      expect(getCachedGalleryPage("all", "")?.hasMore).toBe(false);
    });

    it("shows a renamed chat's new title on the rows it covers, the ones below kept", async () => {
      seed(["a", "b", "c"]);
      listAttachments.mockResolvedValueOnce({ items: [{ ...row("a"), chat_title: "New name" }, row("b")], next_cursor: "after-b" });
      await fetchGalleryPage("token", "all", "");
      expect(ids()).toEqual(["a", "b", "c"]);
      expect(getCachedGalleryPage("all", "")?.items[0]?.chat_title).toBe("New name");
    });

    it.each([[false, "down"], [true, undefined]])("tells of a next page that failed only while its rows stay (pulled: %s)", async (whole, said) => {
      seed(["a", "b", "c"]);
      let fail!: (error: Error) => void;
      listAttachments.mockReturnValueOnce(new Promise((_resolve, reject) => { fail = reject; }));
      const next = fetchGalleryNextPage("token", "all", "");
      listAttachments.mockResolvedValueOnce({ items: ["a", "b"].map(row), next_cursor: "after-b" });
      const first = fetchGalleryPage("token", "all", "", { force: true, whole });
      fail(new Error("down"));
      await first;
      expect((await next).error?.message).toBe(said);
    });

    it("keeps them on Retry after a failed read, which only skips the freshness", async () => {
      seedGalleryPageForTest("all", "", { items: ["a", "b", "c"].map(row), hasMore: true }, "after-c");
      listAttachments.mockResolvedValueOnce({ items: ["a", "b"].map(row), next_cursor: "after-b" });
      await fetchGalleryPage("token", "all", "", { force: true });
      expect(ids()).toEqual(["a", "b", "c"]);
    });

    it("reads anew for a pull made while an automatic read runs", async () => {
      seed(["a", "b", "c"]);
      let land!: (page: object) => void;
      listAttachments.mockReturnValueOnce(new Promise((resolve) => { land = resolve; }));
      const automatic = fetchGalleryPage("token", "all", "");
      listAttachments.mockResolvedValueOnce({ items: ["a", "b"].map(row), next_cursor: "after-b" });
      const pulled = fetchGalleryPage("token", "all", "", { force: true, whole: true });
      land({ items: ["a", "b"].map(row), next_cursor: "after-b" });
      await automatic;
      expect((await pulled).data?.items.map((item) => item.id)).toEqual(["a", "b"]);
    });

    it("drops them when the user pulled to refresh, and shows a renamed chat's new title", async () => {
      seed(["a", "b", "c"]);
      const renamed = { ...row("b"), chat_title: "New name" };
      listAttachments.mockResolvedValueOnce({ items: [row("a"), renamed], next_cursor: "after-b" });
      await fetchGalleryPage("token", "all", "", { force: true, whole: true });
      expect(ids()).toEqual(["a", "b"]);
      expect(getCachedGalleryPage("all", "")?.items[1]?.chat_title).toBe("New name");
    });

    it("drops them under a short page: its cursor may stand on a file the server lost", async () => {
      seed(["a", "b", "c"]);
      await reread(["a"], "after-b");
      expect(ids()).toEqual(["a"]);
    });

    it("drops them when the page is the whole list, or leads into none of them", async () => {
      seed(["a", "b", "c"]);
      await reread(["a", "b"], null);
      expect(ids()).toEqual(["a", "b"]);
      expect(getCachedGalleryPage("all", "")?.hasMore).toBe(false);
      seed(["a", "b", "c"]);
      await reread(["x", "y"], "after-y");
      expect(ids()).toEqual(["x", "y"]);
    });
  });

  it("strips an id from every cached tab", () => {
    seedGalleryPageForTest("all", "", {
      items: [sample.items[0]!, { ...sample.items[0]!, id: "b" }],
      hasMore: false,
    });
    seedGalleryPageForTest("files", "", { items: [sample.items[0]!], hasMore: false });
    removeCachedGalleryItem("a");
    expect(getCachedGalleryPage("all", "")?.items.map((row) => row.id)).toEqual(["b"]);
    expect(getCachedGalleryPage("files", "")?.items).toEqual([]);
  });

  it("prefetch skips when All is already fresh", () => {
    seedGalleryPageForTest("all", "", sample);
    prefetchGallery("token");
    expect(listAttachments).not.toHaveBeenCalled();
  });
});


it("does not repopulate an invalidated cache from an earlier request", async () => {
  invalidateGalleryCache();
  let finish!: (value: unknown) => void;
  listAttachments.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const loading = fetchGalleryPage("token", "all", "");
  invalidateGalleryCache();
  finish({ items: sample.items, next_cursor: null });
  await loading;
  expect(getCachedGalleryPage("all", "")).toBeUndefined();
});

it("does not let an earlier next page replace a refreshed first page", async () => {
  seedGalleryPageForTest("all", "", { ...sample, hasMore: true }, "after-a");
  let finish!: (value: unknown) => void;
  listAttachments.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const more = fetchGalleryNextPage("token", "all", "");
  listAttachments.mockResolvedValueOnce({ items: [{ ...sample.items[0], id: "fresh" }], next_cursor: null });
  await fetchGalleryPage("token", "all", "", { force: true });
  finish({ items: [{ ...sample.items[0], id: "older" }], next_cursor: null });
  await more;
  expect(getCachedGalleryPage("all", "")?.items.map((row) => row.id)).toEqual(["fresh"]);
});

it("does not restore a deleted item when an earlier next page completes", async () => {
  seedGalleryPageForTest("all", "", { ...sample, hasMore: true }, "after-a");
  let finish!: (value: unknown) => void;
  listAttachments.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const more = fetchGalleryNextPage("token", "all", "");
  removeCachedGalleryItem("a");
  listAttachments.mockResolvedValueOnce({ items: [{ ...sample.items[0], id: "b" }], next_cursor: null });
  finish({ items: [{ ...sample.items[0], id: "b" }], next_cursor: null });
  await more;
  expect(getCachedGalleryPage("all", "")?.items.map((row) => row.id)).toEqual(["b"]);
});

it("never exposes a previous account's cached Library page", () => {
  seedGalleryPageForTest("all", "", sample);
  (getSessionGeneration as jest.Mock).mockReturnValue(1);
  expect(getCachedGalleryPage("all", "")).toBeUndefined();
});

it("reads each next page from the cursor the server named", async () => {
  invalidateGalleryCache();
  listAttachments.mockReset();
  const row = (id: string) => ({ ...sample.items[0]!, id });
  seedGalleryPageForTest("all", "", { items: [row("a")], hasMore: true }, "after-a");
  listAttachments.mockResolvedValueOnce({ items: [row("b")], next_cursor: "after-b" });
  await fetchGalleryNextPage("token", "all", "");
  listAttachments.mockResolvedValueOnce({ items: [row("c")], next_cursor: null });
  await fetchGalleryNextPage("token", "all", "");
  expect(listAttachments.mock.calls.map((call) => call[1].cursor)).toEqual(["after-a", "after-b"]);
  expect(getCachedGalleryPage("all", "")).toEqual({ items: [row("a"), row("b"), row("c")], hasMore: false });
});

it("keeps reading from the same row when a loaded file is deleted meanwhile (CLAR-12)", async () => {
  invalidateGalleryCache();
  listAttachments.mockReset();
  const row = (id: string) => ({ ...sample.items[0]!, id });
  seedGalleryPageForTest("all", "", { items: [row("a")], hasMore: true }, "after-a");
  let finish!: (value: unknown) => void;
  listAttachments.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const more = fetchGalleryNextPage("token", "all", "");
  removeCachedGalleryItem("a");
  // An offset would now start past b; the cursor still names a, so b is read.
  finish({ items: [row("b"), row("c")], next_cursor: null });
  expect((await more).data?.items.map((item) => item.id)).toEqual(["b", "c"]);
  expect(listAttachments).toHaveBeenCalledTimes(1);
  expect(listAttachments.mock.calls[0][1].cursor).toBe("after-a");
});

it("stops when the server's cursor does not move", async () => {
  invalidateGalleryCache();
  listAttachments.mockReset();
  seedGalleryPageForTest("all", "", { ...sample, hasMore: true }, "after-a");
  listAttachments.mockResolvedValueOnce({ items: sample.items, next_cursor: "after-a" });
  expect((await fetchGalleryNextPage("token", "all", "")).data?.hasMore).toBe(false);
});

it("keeps at most twenty searches, dropping the least recently used", () => {
  invalidateGalleryCache();
  for (let i = 0; i < 25; i++) seedGalleryPageForTest("all", `query ${i}`, sample);
  expect(getCachedGalleryPage("all", "query 0")).toBeUndefined();
  expect(getCachedGalleryPage("all", "query 5")).toEqual(sample);
  expect(getCachedGalleryPage("all", "query 24")).toEqual(sample);
});
