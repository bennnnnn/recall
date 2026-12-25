import React from "react";
import { Text } from "react-native";
import { act, render, waitFor } from "@testing-library/react-native";

import { useGalleryData } from "@/features/attachments/hooks/useGalleryData";
import type { AttachmentListItem } from "@/lib/api";
import type { GalleryFilter } from "@/features/attachments/model/gallery";

import { api } from "@/lib/api";
import { invalidateGalleryCache, seedGalleryPageForTest } from "@/features/attachments/model/galleryListCache";
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: () => 0,
  requireTokenSession: jest.fn(),
  SessionChangedError: class SessionChangedError extends Error {},
}));

jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ token: "tok" }),
}));

jest.mock("expo-router", () => {
  const { useEffect } = jest.requireActual<typeof import("react")>("react");
  return {
    useFocusEffect: (callback: () => void) => {
      useEffect(callback, [callback]);
    },
  };
});

// Two rows are a full page here.
jest.mock("@/features/attachments/model/gallery", () => ({
  ...jest.requireActual("@/features/attachments/model/gallery"), GALLERY_PAGE_SIZE: 2,
}));

jest.mock("@/lib/api", () => ({
  api: {
    listAttachments: jest.fn(),
  },
}));

function item(id: string): AttachmentListItem {
  return {
    id,
    content_type: "image/png",
    size_bytes: 12,
    download_url: `/attachments/${id}/file`,
    source: "upload",
    created_at: "2026-01-01T00:00:00.000Z",
  };
}

let latest: ReturnType<typeof useGalleryData> | null = null;
let setProbeFilter: ((next: GalleryFilter) => void) | null = null;

function Probe({ filter = "all" }: { filter?: GalleryFilter }) {
  const result = useGalleryData(filter, "");
  React.useLayoutEffect(() => {
    latest = result;
  }, [result]);
  return <Text>{result.items.map((row) => row.id).join(",")}</Text>;
}

function FilterSwitchProbe() {
  const [filter, setFilter] = React.useState<GalleryFilter>("files");
  const result = useGalleryData(filter, "");
  React.useLayoutEffect(() => {
    setProbeFilter = setFilter;
    latest = result;
  }, [result]);
  return <Text>{result.items.map((row) => row.id).join(",")}</Text>;
}

describe("useGalleryData", () => {
  beforeEach(() => {
    latest = null;
    setProbeFilter = null;
    jest.clearAllMocks();
    invalidateGalleryCache();
    (api.listAttachments as jest.Mock).mockReset();
  });

  it("skips a second silent reset while the list is still fresh", async () => {
    const list = api.listAttachments as jest.Mock;
    list.mockResolvedValue({ items: [item("a")], next_cursor: null });

    await act(async () => {
      render(<Probe />);
    });
    await waitFor(() => {
      expect(latest?.items.map((row) => row.id)).toEqual(["a"]);
    });
    expect(list).toHaveBeenCalledTimes(1);

    await act(async () => {
      await latest?.retry();
    });
    expect(list).toHaveBeenCalledTimes(1);
  });

  it("keeps the grid when a later page fails", async () => {
    const list = api.listAttachments as jest.Mock;
    list
      .mockResolvedValueOnce({ items: [item("a"), item("b")], next_cursor: "next" })
      .mockRejectedValueOnce(new Error("network"));

    await act(async () => {
      render(<Probe />);
    });
    await waitFor(() => {
      expect(latest?.items.map((row) => row.id)).toEqual(["a", "b"]);
    });

    await act(async () => {
      latest?.loadMore();
    });
    await waitFor(() => {
      expect(list).toHaveBeenCalledTimes(2);
    });
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b"]);
    expect(latest?.error).toBe(false);
  });

  it("refetches when the visible filter changes even if another tab is fresh", async () => {
    const list = api.listAttachments as jest.Mock;
    list
      .mockResolvedValueOnce({ items: [item("pdf-1")], next_cursor: null })
      .mockResolvedValueOnce({ items: [item("img-1")], next_cursor: null });

    await act(async () => {
      render(<FilterSwitchProbe />);
    });
    await waitFor(() => {
      expect(latest?.items.map((row) => row.id)).toEqual(["pdf-1"]);
    });

    await act(async () => {
      setProbeFilter?.("all");
    });
    await waitFor(() => {
      expect(latest?.items.map((row) => row.id)).toEqual(["img-1"]);
    });
    expect(list).toHaveBeenCalledTimes(2);
  });

  it("hydrates from cache without refetching while fresh", async () => {
    const list = api.listAttachments as jest.Mock;
    seedGalleryPageForTest("all", "", { items: [item("cached")], hasMore: false });

    await act(async () => {
      render(<Probe />);
    });
    await waitFor(() => {
      expect(latest?.items.map((row) => row.id)).toEqual(["cached"]);
    });
    expect(list).not.toHaveBeenCalled();
  });

  it("restores a fresh tab snapshot without refetching", async () => {
    const list = api.listAttachments as jest.Mock;
    list
      .mockResolvedValueOnce({ items: [item("pdf-1")], next_cursor: null })
      .mockResolvedValueOnce({ items: [item("img-1")], next_cursor: null });

    await act(async () => {
      render(<FilterSwitchProbe />);
    });
    await waitFor(() => {
      expect(latest?.items.map((row) => row.id)).toEqual(["pdf-1"]);
    });

    await act(async () => {
      setProbeFilter?.("all");
    });
    await waitFor(() => {
      expect(latest?.items.map((row) => row.id)).toEqual(["img-1"]);
    });

    await act(async () => {
      setProbeFilter?.("files");
    });
    await waitFor(() => {
      expect(latest?.items.map((row) => row.id)).toEqual(["pdf-1"]);
    });
    expect(list).toHaveBeenCalledTimes(2);
  });

  it("drops a missing attachment from the grid", async () => {
    const list = api.listAttachments as jest.Mock;
    list.mockResolvedValue({ items: [item("a"), item("b")], next_cursor: null });

    await act(async () => {
      render(<Probe />);
    });
    await waitFor(() => {
      expect(latest?.items.map((row) => row.id)).toEqual(["a", "b"]);
    });

    await act(async () => {
      latest?.removeItem("a");
    });
    expect(latest?.items.map((row) => row.id)).toEqual(["b"]);
  });

  it("appends the next page after loadMore", async () => {
    const list = api.listAttachments as jest.Mock;
    list
      .mockResolvedValueOnce({ items: [item("a")], next_cursor: "next" })
      .mockResolvedValueOnce({ items: [item("b")], next_cursor: null });

    await act(async () => {
      render(<Probe />);
    });
    await waitFor(() => {
      expect(latest?.items.map((row) => row.id)).toEqual(["a"]);
    });

    await act(async () => {
      latest?.loadMore();
    });
    await waitFor(() => {
      expect(latest?.items.map((row) => row.id)).toEqual(["a", "b"]);
    });
  });
});


it("ignores a slow tab request after switching to a fresh cached tab", async () => {
  invalidateGalleryCache();
  seedGalleryPageForTest("files", "", { items: [item("cached-file")], hasMore: false });
  let finish!: (value: unknown) => void;
  (api.listAttachments as jest.Mock).mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const view = await render(<Probe filter="all" />);
  await view.rerender(<Probe filter="files" />);
  await act(async () => { finish({ items: [item("old-image")], next_cursor: null }); });
  expect(latest?.items.map((row) => row.id)).toEqual(["cached-file"]);
});

it("offers an explicit next-page retry without discarding existing rows", async () => {
  invalidateGalleryCache();
  (api.listAttachments as jest.Mock)
    .mockResolvedValueOnce({ items: [item("a")], next_cursor: "next" })
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce({ items: [item("b")], next_cursor: null });
  await render(<Probe />);
  await act(async () => { latest?.loadMore(); });
  expect(latest?.items.map((row) => row.id)).toEqual(["a"]);
  // A next page failed, not a refresh: the footer says "Couldn't load more".
  expect(latest?.pageError).toBe("more");
  await act(async () => { await latest?.retryPage(); });
  expect(latest?.items.map((row) => row.id)).toEqual(["a", "b"]);
  expect(latest?.pageError).toBe(false);
});

describe("pull to refresh", () => {
  beforeEach(() => {
    latest = null;
    jest.clearAllMocks();
    invalidateGalleryCache();
    (api.listAttachments as jest.Mock).mockReset();
  });

  it("reports a failure while it keeps the items on screen", async () => {
    const list = api.listAttachments as jest.Mock;
    list
      .mockResolvedValueOnce({ items: [item("a")], next_cursor: null })
      .mockRejectedValueOnce(new Error("offline"));

    await act(async () => {
      render(<Probe />);
    });
    await waitFor(() => {
      expect(latest?.items.map((row) => row.id)).toEqual(["a"]);
    });

    let ok: boolean | undefined;
    await act(async () => {
      ok = await latest?.refresh();
    });
    expect(ok).toBe(false);
    expect(latest?.items.map((row) => row.id)).toEqual(["a"]);
    expect(latest?.pullRefreshing).toBe(false);
    // A failed refresh is not a failed next page: the footer never says "Couldn't load more".
    expect(latest?.pageError).toBe("refresh");
  });

  it("reports a success", async () => {
    const list = api.listAttachments as jest.Mock;
    list
      .mockResolvedValueOnce({ items: [item("a")], next_cursor: null })
      .mockResolvedValueOnce({ items: [item("a"), item("b")], next_cursor: null });

    await act(async () => {
      render(<Probe />);
    });
    await waitFor(() => {
      expect(latest?.items.map((row) => row.id)).toEqual(["a"]);
    });
    let ok: boolean | undefined;
    await act(async () => {
      ok = await latest?.refresh();
    });
    expect(ok).toBe(true);
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b"]);
  });

  it("reads the list whole, over a page loaded below it", async () => {
    seedGalleryPageForTest("all", "", { items: ["a", "b", "c"].map(item), hasMore: true }, "after-c");
    await render(<Probe />);
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b", "c"]);
    (api.listAttachments as jest.Mock).mockResolvedValueOnce({ items: ["a", "b"].map(item), next_cursor: "after-b" });
    await act(async () => { await latest?.refresh(); });
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b"]);
  });

  it("is the only read that drops the pages below: a reconnect's keeps them", async () => {
    seedGalleryPageForTest("all", "", { items: ["a", "b", "c"].map(item), hasMore: true }, "after-c");
    await render(<Probe />);
    (api.listAttachments as jest.Mock).mockResolvedValueOnce({ items: ["a", "b"].map(item), next_cursor: "after-b" });
    await act(async () => { await latest?.retry({ reset: true, force: true }); });
    expect(api.listAttachments).toHaveBeenCalledTimes(1);
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b", "c"]);
  });

  it.each(["after", "before"])("shows a next page that lands %s a reconnect's read", async (order) => {
    seedGalleryPageForTest("all", "", { items: ["a", "b", "c", "d"].map(item), hasMore: true }, "after-d");
    await render(<Probe />);
    let landNext!: (page: object) => void;
    let landFirst!: (page: object) => void;
    (api.listAttachments as jest.Mock)
      .mockReturnValueOnce(new Promise((resolve) => { landNext = resolve; }))
      .mockReturnValueOnce(new Promise((resolve) => { landFirst = resolve; }));
    await act(async () => { latest?.loadMore(); });
    await act(async () => { void latest?.retry({ reset: true, force: true }); });
    const lands = [
      () => landFirst({ items: ["a", "b"].map(item), next_cursor: "after-b" }),
      () => landNext({ items: [item("e")], next_cursor: null }),
    ];
    if (order === "before") lands.reverse();
    await act(async () => { lands[0](); });
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b", "c", "d"]);
    await act(async () => { lands[1](); });
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b", "c", "d", "e"]);
    expect(api.listAttachments).toHaveBeenCalledTimes(2);
  });

  it.each(["after", "before"])("offers Retry for a next page that fails %s a reconnect's read", async (order) => {
    seedGalleryPageForTest("all", "", { items: ["a", "b", "c", "d"].map(item), hasMore: true }, "after-d");
    await render(<Probe />);
    let failNext!: (error: Error) => void;
    let landFirst!: (page: object) => void;
    (api.listAttachments as jest.Mock)
      .mockReturnValueOnce(new Promise((_resolve, reject) => { failNext = reject; }))
      .mockReturnValueOnce(new Promise((resolve) => { landFirst = resolve; }));
    await act(async () => { latest?.loadMore(); });
    await act(async () => { void latest?.retry({ reset: true, force: true }); });
    const lands = [
      () => landFirst({ items: ["a", "b"].map(item), next_cursor: "after-b" }),
      () => failNext(new Error("down")),
    ];
    if (order === "before") lands.reverse();
    await act(async () => { lands[0](); });
    await act(async () => { lands[1](); });
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b", "c", "d"]);
    expect(latest?.pageError).toBe("more");

    (api.listAttachments as jest.Mock).mockResolvedValueOnce({ items: [item("e")], next_cursor: null });
    await act(async () => { await latest?.retryPage(); });
    expect(api.listAttachments).toHaveBeenLastCalledWith("tok", expect.objectContaining({ cursor: "after-d" }));
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b", "c", "d", "e"]);
    expect(latest?.pageError).toBe(false);
  });

  it("adds a next page over the only page loaded, read again unchanged meanwhile", async () => {
    seedGalleryPageForTest("all", "", { items: ["a", "b"].map(item), hasMore: true }, "after-b");
    await render(<Probe />);
    let landNext!: (page: object) => void;
    (api.listAttachments as jest.Mock)
      .mockReturnValueOnce(new Promise((resolve) => { landNext = resolve; }))
      .mockResolvedValueOnce({ items: ["a", "b"].map(item), next_cursor: "after-b" });
    await act(async () => { latest?.loadMore(); });
    await act(async () => { await latest?.retry({ reset: true, force: true }); });
    await act(async () => { landNext({ items: [item("c")], next_cursor: null }); });
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b", "c"]);
  });

  it("reads the first page again on Retry when both reads failed", async () => {
    seedGalleryPageForTest("all", "", { items: ["a", "b"].map(item), hasMore: true }, "after-b");
    await render(<Probe />);
    let failNext!: (error: Error) => void;
    (api.listAttachments as jest.Mock)
      .mockReturnValueOnce(new Promise((_resolve, reject) => { failNext = reject; }))
      .mockRejectedValueOnce(new Error("down"));
    await act(async () => { latest?.loadMore(); });
    await act(async () => { await latest?.retry({ reset: true, force: true }); });
    await act(async () => { failNext(new Error("down")); });
    expect(latest?.pageError).toBe("refresh");
    (api.listAttachments as jest.Mock).mockResolvedValueOnce({ items: ["new", "a", "b"].map(item), next_cursor: null });
    await act(async () => { await latest?.retryPage(); });
    expect((api.listAttachments as jest.Mock).mock.lastCall?.[1].cursor).toBeUndefined();
    expect(latest?.items.map((row) => row.id)).toEqual(["new", "a", "b"]);
    expect(latest?.pageError).toBe(false);
  });

  it("shows the next page is on its way until it lands, a first page read meanwhile or not", async () => {
    seedGalleryPageForTest("all", "", { items: ["a", "b"].map(item), hasMore: true }, "after-b");
    await render(<Probe />);
    let landNext!: (page: object) => void;
    (api.listAttachments as jest.Mock)
      .mockReturnValueOnce(new Promise((resolve) => { landNext = resolve; }))
      .mockResolvedValueOnce({ items: ["a", "b"].map(item), next_cursor: "after-b" });
    await act(async () => { latest?.loadMore(); });
    await act(async () => { await latest?.retry({ reset: true, force: true }); });
    expect(latest?.loadingMore).toBe(true);
    await act(async () => { landNext({ items: [item("c")], next_cursor: null }); });
    expect(latest?.loadingMore).toBe(false);
  });

  it("reads a next page asked for under the first page's read once that lands", async () => {
    const now = jest.spyOn(Date, "now").mockReturnValue(0);
    seedGalleryPageForTest("all", "", { items: ["a", "b"].map(item), hasMore: true }, "after-b");
    now.mockRestore();
    let landFirst!: (page: object) => void;
    (api.listAttachments as jest.Mock)
      .mockReturnValueOnce(new Promise((resolve) => { landFirst = resolve; }))
      .mockResolvedValueOnce({ items: [item("c")], next_cursor: null });
    await render(<Probe />); // the focus read is out
    await act(async () => { latest?.loadMore(); latest?.loadMore(); });
    expect(api.listAttachments).toHaveBeenCalledTimes(1);
    await act(async () => { landFirst({ items: ["a", "b"].map(item), next_cursor: "after-b" }); });
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b", "c"]);
    expect(api.listAttachments).toHaveBeenCalledTimes(2);
  });

  it("keeps a next page waiting through a pull that overtakes the first page's read", async () => {
    const now = jest.spyOn(Date, "now").mockReturnValue(0);
    seedGalleryPageForTest("all", "", { items: ["a", "b"].map(item), hasMore: true }, "after-b");
    now.mockRestore();
    const land: ((page: object) => void)[] = [];
    const later = () => new Promise((resolve) => { land.push(resolve); });
    const first = { items: ["a", "b"].map(item), next_cursor: "after-b" };
    (api.listAttachments as jest.Mock).mockImplementationOnce(later).mockImplementationOnce(later)
      .mockResolvedValueOnce({ items: [item("c")], next_cursor: null });
    await render(<Probe />); // the focus read is out
    await act(async () => { latest?.loadMore(); void latest?.refresh(); });
    await act(async () => { land[0]?.(first); });
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b"]);
    await act(async () => { land[1]?.(first); });
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b", "c"]);
  });

  it("starts no next page queued on a filter left before its first page landed", async () => {
    const now = jest.spyOn(Date, "now").mockReturnValue(0);
    seedGalleryPageForTest("all", "", { items: ["a", "b"].map(item), hasMore: true }, "after-b");
    now.mockRestore();
    seedGalleryPageForTest("files", "", { items: [item("f")], hasMore: true }, "after-f");
    let landAll!: (page: object) => void;
    (api.listAttachments as jest.Mock).mockReturnValueOnce(new Promise((resolve) => { landAll = resolve; }));
    await render(<FilterSwitchProbe />);
    await act(async () => { setProbeFilter?.("all"); });
    await act(async () => { latest?.loadMore(); });
    await act(async () => { setProbeFilter?.("files"); });
    await act(async () => { landAll({ items: ["a", "b"].map(item), next_cursor: "after-b" }); });
    expect(latest?.items.map((row) => row.id)).toEqual(["f"]);
    expect(api.listAttachments).toHaveBeenCalledTimes(1);
  });

  it("lands a filter's next page though another filter asked for its own since", async () => {
    seedGalleryPageForTest("all", "", { items: ["a", "b"].map(item), hasMore: true }, "after-b");
    seedGalleryPageForTest("files", "", { items: [item("f")], hasMore: true }, "after-f");
    let landAll!: (page: object) => void;
    (api.listAttachments as jest.Mock)
      .mockReturnValueOnce(new Promise((resolve) => { landAll = resolve; }))
      .mockReturnValueOnce(new Promise(() => {}));
    await render(<FilterSwitchProbe />);
    await act(async () => { setProbeFilter?.("all"); });
    await act(async () => { latest?.loadMore(); });
    await act(async () => { setProbeFilter?.("files"); });
    await act(async () => { latest?.loadMore(); });
    await act(async () => { setProbeFilter?.("all"); });
    await act(async () => { landAll({ items: [item("c")], next_cursor: null }); });
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b", "c"]);
  });

  it("says nothing of an old next page once a newer one landed", async () => {
    seedGalleryPageForTest("all", "", { items: ["a", "b"].map(item), hasMore: true }, "after-b");
    let landFiles!: (page: object) => void;
    let failNext!: (error: Error) => void;
    (api.listAttachments as jest.Mock)
      .mockReturnValueOnce(new Promise((resolve) => { landFiles = resolve; })) // Files, never read: slow
      .mockReturnValueOnce(new Promise((_resolve, reject) => { failNext = reject; }))
      .mockResolvedValueOnce({ items: [item("c")], next_cursor: null });
    await render(<FilterSwitchProbe />);
    await act(async () => { setProbeFilter?.("all"); });
    await act(async () => { latest?.loadMore(); });
    await act(async () => { setProbeFilter?.("files"); });
    await act(async () => { failNext(new Error("down")); });
    await act(async () => { setProbeFilter?.("all"); });
    await act(async () => { latest?.loadMore(); });
    await act(async () => { landFiles({ items: [item("f")], next_cursor: null }); });
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b", "c"]);
    expect(latest?.pageError).toBe(false);
  });

  it("drops a next page when a pull waits behind the read it landed under", async () => {
    seedGalleryPageForTest("all", "", { items: ["a", "b", "c", "d"].map(item), hasMore: true }, "after-d");
    await render(<Probe />);
    const lands: ((page: object) => void)[] = [];
    (api.listAttachments as jest.Mock).mockImplementation(() => new Promise((resolve) => { lands.push(resolve); }));
    const first = { items: ["a", "b"].map(item), next_cursor: "after-b" };
    await act(async () => { latest?.loadMore(); });
    await act(async () => { void latest?.retry({ reset: true, force: true }); });
    let pulled: Promise<boolean> | undefined;
    await act(async () => { pulled = latest?.refresh(); });
    await act(async () => { lands[0]({ items: [item("e")], next_cursor: null }); });
    await act(async () => { lands[1](first); });
    await act(async () => { lands[2](first); await pulled; });
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b"]);
    await act(async () => { latest?.loadMore(); });
    expect(api.listAttachments).toHaveBeenLastCalledWith("tok", expect.objectContaining({ cursor: "after-b" }));
  });

  it("shows no next page of a filter that was left", async () => {
    seedGalleryPageForTest("all", "", { items: ["a", "b"].map(item), hasMore: true }, "after-b");
    seedGalleryPageForTest("files", "", { items: [item("f")], hasMore: false });
    let land!: (page: object) => void;
    (api.listAttachments as jest.Mock).mockReturnValueOnce(new Promise((resolve) => { land = resolve; }));
    await render(<FilterSwitchProbe />);
    await act(async () => { setProbeFilter?.("all"); });
    await act(async () => { latest?.loadMore(); });
    expect(api.listAttachments).toHaveBeenCalledTimes(1);
    await act(async () => { setProbeFilter?.("files"); });
    await act(async () => { land({ items: [item("c")], next_cursor: null }); });
    expect(latest?.items.map((row) => row.id)).toEqual(["f"]);
  });

  it("brings back no file deleted while a next page waited on another filter's read", async () => {
    seedGalleryPageForTest("all", "", { items: ["a", "b"].map(item), hasMore: true }, "after-b");
    const lands: ((page: object) => void)[] = [];
    (api.listAttachments as jest.Mock).mockImplementation(() => new Promise((resolve) => { lands.push(resolve); }));
    await render(<FilterSwitchProbe />); // Files, never read: slow
    await act(async () => { setProbeFilter?.("all"); });
    await act(async () => { latest?.loadMore(); });
    await act(async () => { setProbeFilter?.("files"); });
    const [files, next] = [lands[0], lands[1]];
    await act(async () => { next({ items: [item("c")], next_cursor: null }); });
    await act(async () => { setProbeFilter?.("all"); });
    await act(async () => { latest?.removeItem("a"); });
    await act(async () => { for (const land of [files, ...lands.slice(2)]) land({ items: [item("f")], next_cursor: null }); });
    expect(latest?.items.map((row) => row.id)).toEqual(["b", "c"]);
  });

  it("is not undone by a reconnect while it waits on the read before it", async () => {
    const now = jest.spyOn(Date, "now").mockReturnValue(0);
    seedGalleryPageForTest("all", "", { items: ["a", "b", "c"].map(item), hasMore: true }, "after-c");
    now.mockRestore();
    const first = { items: ["a", "b"].map(item), next_cursor: "after-b" };
    let land!: (page: object) => void;
    (api.listAttachments as jest.Mock)
      .mockReturnValueOnce(new Promise((resolve) => { land = resolve; }))
      .mockResolvedValueOnce(first);
    await render(<Probe />); // the focus read is out
    let pulled: Promise<boolean> | undefined;
    await act(async () => { pulled = latest?.refresh(); });
    await act(async () => { void latest?.retry({ reset: true }); }); // as the reconnect reads
    await act(async () => { land(first); await pulled; });
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b"]);
  });

  it("lands on its filter come back to while it waits", async () => {
    const now = jest.spyOn(Date, "now").mockReturnValue(0);
    seedGalleryPageForTest("all", "", { items: ["a", "b", "c"].map(item), hasMore: true }, "after-c");
    now.mockRestore();
    seedGalleryPageForTest("files", "", { items: [item("f")], hasMore: false });
    const first = { items: ["a", "b"].map(item), next_cursor: "after-b" };
    let land!: (page: object) => void;
    let landWhole!: (page: object) => void;
    (api.listAttachments as jest.Mock)
      .mockReturnValueOnce(new Promise((resolve) => { land = resolve; }))
      .mockReturnValueOnce(new Promise((resolve) => { landWhole = resolve; }));
    await render(<FilterSwitchProbe />);
    await act(async () => { setProbeFilter?.("all"); }); // its automatic read is out
    let pulled: Promise<boolean> | undefined;
    await act(async () => { pulled = latest?.refresh(); });
    await act(async () => { setProbeFilter?.("files"); });
    await act(async () => { land(first); });
    // The automatic read has landed, and its list is fresh: the pull's is still to come.
    await act(async () => { setProbeFilter?.("all"); });
    await act(async () => { landWhole(first); await pulled; });
    expect(latest?.items.map((row) => row.id)).toEqual(["a", "b"]);
    expect(api.listAttachments).toHaveBeenCalledTimes(2);
  });

  it("clears its spinner when another read of the page starts while it waits", async () => {
    // Coming back to the screen or the API answering after an outage reads the page again.
    const list = api.listAttachments as jest.Mock;
    let finish!: (value: unknown) => void;
    list
      .mockResolvedValueOnce({ items: [item("a")], next_cursor: null })
      .mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }))
      .mockResolvedValue({ items: [item("a"), item("b")], next_cursor: null });
    await render(<Probe />);

    let pulled: Promise<boolean> | undefined;
    await act(async () => { pulled = latest?.refresh(); });
    expect(latest?.pullRefreshing).toBe(true);
    let read: Promise<boolean> | undefined;
    await act(async () => { read = latest?.retry({ force: true }); });
    await act(async () => {
      finish({ items: [item("a")], next_cursor: null });
      await pulled;
      await read;
    });
    expect(latest?.pullRefreshing).toBe(false);
  });
});
