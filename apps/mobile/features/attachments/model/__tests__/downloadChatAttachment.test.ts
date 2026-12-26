import { getInfoAsync, readDirectoryAsync, deleteAsync, moveAsync } from "expo-file-system/legacy";
import * as MediaLibrary from "expo-media-library";
import { shareAsync } from "expo-sharing";
import { Platform, Share } from "react-native";

import { ATTACHMENT_FILE_MAX_AGE_MS } from "@/features/attachments/model/attachmentFileStore";
import { downloadAttachmentFile } from "@/features/attachments/model/fetchAttachmentBytes";
import { shareOneAtATime } from "@/lib/share/file";
import { ShareInProgressError } from "@/lib/share/unavailable";
import {
  ensureLocalAttachmentFile,
  getCachedAttachmentFile,
  resetLocalAttachmentFileCache,
  clearLocalAttachmentFileCache,
  downloadChatAttachment,
  invalidateCachedAttachmentFile,
  removeCachedAttachmentFiles,
  saveChatAttachmentToLibrary,
  shareChatAttachment,
} from "@/features/attachments/model/downloadChatAttachment";

/** A fake cache directory: path → size and modification time (seconds). */
const mockDisk = new Map<string, { size: number; mtime: number; dir?: boolean }>();

jest.mock("expo-file-system/legacy", () => ({
  cacheDirectory: "file:///cache/",
  getInfoAsync: jest.fn(),
  readDirectoryAsync: jest.fn(),
  deleteAsync: jest.fn(),
  moveAsync: jest.fn(),
  copyAsync: jest.fn(async () => undefined),
  makeDirectoryAsync: jest.fn(async () => undefined),
}));

jest.mock("expo-media-library", () => ({
  requestPermissionsAsync: jest.fn(async () => ({ granted: true })),
  Asset: { create: jest.fn(async () => ({})) },
}));

jest.mock("react-native", () => ({
  Platform: { OS: "ios" },
  Share: { share: jest.fn(async () => undefined) },
}));

// expo-sharing is loaded only when its native module is in the build.
let mockHasSharing = true;
jest.mock("expo-modules-core", () => ({
  requireOptionalNativeModule: (name: string) => (name === "ExpoSharing" && mockHasSharing ? {} : null),
}));
jest.mock("expo-sharing", () => ({ shareAsync: jest.fn(async () => undefined) }));

jest.mock("@/features/attachments/model/fetchAttachmentBytes", () => ({
  downloadAttachmentFile: jest.fn(),
}));

let mockGeneration = 0;
let mockUuid = 0;
jest.mock("@/lib/config", () => ({ getApiUrl: () => "https://api.test" }));
jest.mock("expo-crypto", () => ({
  randomUUID: () => `unique-${++mockUuid}`,
  CryptoDigestAlgorithm: { SHA256: "SHA-256" },
  // FNV-1a, repeated with different seeds: deterministic hex, distinct per input.
  digestStringAsync: async (_algorithm: string, value: string) =>
    [0x811c9dc5, 0x01000193, 0x2545f491, 0x9e3779b9].map((seed) => {
      let hash = seed;
      for (let i = 0; i < value.length; i++) hash = Math.imul(hash ^ value.charCodeAt(i), 16777619) >>> 0;
      return hash.toString(16).padStart(8, "0");
    }).join("").repeat(2),
}));
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: () => mockGeneration,
  requireTokenSession: jest.fn(),
  SessionChangedError: class extends Error { constructor() { super("Session changed"); } },
}));

const nowSeconds = () => Math.floor(Date.now() / 1000);

function downloadWrites(path: string): void {
  mockDisk.set(path, { size: 4, mtime: nowSeconds() });
}

beforeEach(() => {
  jest.clearAllMocks();
  mockDisk.clear();
  resetLocalAttachmentFileCache();
  mockGeneration = 0;
  mockHasSharing = true;
  (Platform as { OS: string }).OS = "ios";
  jest.mocked(getInfoAsync).mockReset().mockImplementation(async (path: string) => {
    const file = mockDisk.get(path);
    return file
      ? { exists: true, isDirectory: Boolean(file.dir), uri: path, size: file.size, modificationTime: file.mtime }
      : { exists: false, isDirectory: false, uri: path };
  });
  jest.mocked(readDirectoryAsync).mockReset().mockImplementation(async () =>
    [...mockDisk.keys()].map((path) => path.slice("file:///cache/".length)));
  jest.mocked(deleteAsync).mockReset().mockImplementation(async (path: string) => { mockDisk.delete(path); });
  jest.mocked(moveAsync).mockReset().mockImplementation(async ({ from, to }) => {
    const file = mockDisk.get(from);
    if (!file) throw new Error("missing");
    mockDisk.delete(from);
    mockDisk.set(to, file);
  });
  jest.mocked(downloadAttachmentFile).mockReset().mockImplementation(async (_uri, dest) => downloadWrites(dest));
});

describe("ensureLocalAttachmentFile", () => {
  it("downloads natively once, then reuses the copy", async () => {
    const uri = "https://api.test/attachments/abc/file";
    const local = await ensureLocalAttachmentFile({ uri, token: "tok", fileName: "cat.jpg" });

    expect(downloadAttachmentFile).toHaveBeenCalledWith(uri, expect.stringMatching(/\.part$/), "tok", expect.any(AbortSignal), expect.any(Function));
    expect(local).toMatch(/^file:\/\/\/cache\/att-[0-9a-f]{16}-[0-9a-f]{8}-cat\.jpg$/);
    expect(mockDisk.has(local)).toBe(true);
    expect(getCachedAttachmentFile(uri)).toBe(local);

    await ensureLocalAttachmentFile({ uri, token: "tok", fileName: "cat.jpg" });
    expect(downloadAttachmentFile).toHaveBeenCalledTimes(1);
  });

  it("finds the copy an earlier app run wrote under the same name", async () => {
    const uri = "https://api.test/attachments/abc/file";
    const first = await ensureLocalAttachmentFile({ uri, token: "tok", fileName: "cat.jpg" });
    resetLocalAttachmentFileCache(); // A cold restart loses all in-memory ownership.
    const second = await ensureLocalAttachmentFile({ uri, token: "tok", fileName: "cat.jpg" });
    expect(second).toBe(first);
    expect(downloadAttachmentFile).toHaveBeenCalledTimes(1);
  });

  // Review of #3191: an earlier run's file is held while it is checked, so a sweep another
  // download starts meanwhile never deletes the file this read returns.
  it("keeps an earlier run's file a sweep finds while it is checked", async () => {
    const uri = "https://api.test/attachments/old/file";
    const earlier = await ensureLocalAttachmentFile({ uri, token: "tok", fileName: "old.jpg" });
    resetLocalAttachmentFileCache(); // A cold restart: nothing in memory owns it.
    // A viewer has another file open; closing it sweeps the cache.
    const viewer = new AbortController();
    await ensureLocalAttachmentFile({ uri: "https://api.test/attachments/new/file", token: "tok", fileName: "new.jpg", signal: viewer.signal });
    // The viewer's own finish sweeps too: let it end before the earlier file ages, so only the
    // sweep its close starts can find it.
    for (let turn = 0; turn < 10; turn++) await new Promise((resolve) => setTimeout(resolve, 0));
    mockDisk.set(earlier, { size: 4, mtime: 0 }); // Past its age: a sweep's candidate.
    const answer = jest.mocked(getInfoAsync).getMockImplementation()!;
    let checks = 0;
    jest.mocked(getInfoAsync).mockImplementation(async (path, options) => {
      const info = await answer(path, options);
      if (path === earlier && ++checks === 1) {
        // The read's own check finds the file; before it takes it, the viewer closes.
        viewer.abort();
        for (let turn = 0; turn < 10; turn++) await new Promise((resolve) => setTimeout(resolve, 0));
      }
      return info;
    });
    const local = await ensureLocalAttachmentFile({ uri, token: "tok", fileName: "old.jpg" });
    expect(local).toBe(earlier);
    expect(mockDisk.has(local)).toBe(true);
    expect(checks).toBeGreaterThan(1); // The sweep looked at it, and left it.
    expect(downloadAttachmentFile).toHaveBeenCalledTimes(2); // The first run's and the viewer's.
    // Its own finish sweeps again: let that end here, not in the next test.
    for (let turn = 0; turn < 10; turn++) await new Promise((resolve) => setTimeout(resolve, 0));
  });

  // Review of #3191: a reader arriving while a sweep deletes its file waits for the delete and
  // downloads afresh, never takes the path the delete is about to remove.
  // Cold: an earlier run's file, which this run finds only by its name on disk.
  it.each([false, true])("downloads afresh a file a sweep is deleting when it is read (cold %s)", async (cold) => {
    const uri = "https://api.test/attachments/aged/file";
    const aged = await ensureLocalAttachmentFile({ uri, token: "tok", fileName: "aged.pdf" });
    for (let turn = 0; turn < 10; turn++) await new Promise((resolve) => setTimeout(resolve, 0));
    if (cold) resetLocalAttachmentFileCache();
    mockDisk.set(aged, { size: 4, mtime: 0 }); // Past its age: the next sweep's candidate.
    // A week on, even its use this run is past the age limit.
    const realNow = Date.now();
    const clock = jest.spyOn(Date, "now").mockReturnValue(realNow + ATTACHMENT_FILE_MAX_AGE_MS + 1);
    let finishDelete: (() => void) | null = null;
    const remove = jest.mocked(deleteAsync).getMockImplementation()!;
    jest.mocked(deleteAsync).mockImplementation(async (path, options) => {
      // Only the sweep's delete is slow: the fresh copy's publish deletes the same path again.
      if (path !== aged || finishDelete) return remove(path, options);
      await new Promise<void>((resolve) => { finishDelete = resolve; });
      return remove(path, options);
    });
    // Another download's finish sweeps; its native delete of the aged file is still running.
    await ensureLocalAttachmentFile({ uri: "https://api.test/attachments/other/file", token: "tok", fileName: "other.pdf" });
    while (!finishDelete) await new Promise((resolve) => setTimeout(resolve, 0));
    expect(getCachedAttachmentFile(uri)).toBeNull();
    const viewer = new AbortController();
    const reading = ensureLocalAttachmentFile({ uri, token: "tok", fileName: "aged.pdf", signal: viewer.signal });
    for (let turn = 0; turn < 10; turn++) await new Promise((resolve) => setTimeout(resolve, 0));
    (finishDelete as () => void)();
    const local = await reading;
    expect(mockDisk.has(local)).toBe(true);
    expect(downloadAttachmentFile).toHaveBeenCalledTimes(3); // Aged, other, and aged again.
    viewer.abort();
    for (let turn = 0; turn < 10; turn++) await new Promise((resolve) => setTimeout(resolve, 0));
    clock.mockRestore();
  });

  // Review of #3191: an old copy just read (a PDF reopened to its page) was the next sweep's,
  // by its disk time, once its viewer closed, and downloaded again on the next open.
  it("keeps an old copy this run just read through the sweep after its viewer closes", async () => {
    const uri = "https://api.test/attachments/kept/file";
    const kept = await ensureLocalAttachmentFile({ uri, token: "tok", fileName: "kept.pdf" });
    for (let turn = 0; turn < 10; turn++) await new Promise((resolve) => setTimeout(resolve, 0));
    mockDisk.set(kept, { size: 4, mtime: 0 }); // Written long ago, by its disk time.
    const viewer = new AbortController();
    expect(await ensureLocalAttachmentFile({ uri, token: "tok", fileName: "kept.pdf", signal: viewer.signal })).toBe(kept);
    viewer.abort();
    // Another download's finish sweeps.
    await ensureLocalAttachmentFile({ uri: "https://api.test/attachments/next/file", token: "tok", fileName: "next.pdf" });
    for (let turn = 0; turn < 10; turn++) await new Promise((resolve) => setTimeout(resolve, 0));
    expect(mockDisk.has(kept)).toBe(true);
  });

  it("names a file by its URL without credentials, and keeps thumbnails apart", async () => {
    const original = await ensureLocalAttachmentFile({ uri: "https://api.test/attachments/abc/file", token: "tok" });
    const thumb = await ensureLocalAttachmentFile({ uri: "https://api.test/attachments/abc/file?w=296", token: "tok" });
    expect(thumb).not.toBe(original);
    // Same attachment, same prefix: a delete finds both after a restart.
    expect(thumb.split("-")[1]).toBe(original.split("-")[1]);
    expect(original).not.toContain("tok");
  });

  it("rejects, and leaves no partial file, when the download fails", async () => {
    jest.mocked(downloadAttachmentFile).mockImplementationOnce(async (_uri, dest) => {
      downloadWrites(dest);
      throw new Error("Could not load attachment.");
    });
    await expect(ensureLocalAttachmentFile({ uri: "https://api.test/attachments/missing/file", token: "tok" }))
      .rejects.toThrow("Could not load attachment.");
    expect(mockDisk.size).toBe(0);
  });

  // Review of #3190: a native download that ignored Cancel could write its partial file after the
  // cleanup removed it, leaving an orphan in the cache.
  it("removes a cancelled download's partial file only once the download has settled", async () => {
    let land = () => {};
    jest.mocked(downloadAttachmentFile).mockImplementationOnce((_uri, dest, _token, signal, onAbandoned) => {
      const settled = new Promise<void>((resolve) => { land = () => { downloadWrites(dest); resolve(); }; });
      return new Promise<void>((_resolve, reject) => {
        signal?.addEventListener("abort", () => {
          onAbandoned?.(settled);
          reject(Object.assign(new Error("aborted"), { name: "AbortError" }));
        });
      });
    });
    const controller = new AbortController();
    const job = ensureLocalAttachmentFile({ uri: "https://api.test/attachments/slow/file", token: "tok", signal: controller.signal });
    while (!jest.mocked(downloadAttachmentFile).mock.calls.length) await new Promise((resolve) => setTimeout(resolve, 0));
    controller.abort();
    await expect(job).rejects.toMatchObject({ name: "AbortError" });
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(deleteAsync).not.toHaveBeenCalledWith(expect.stringMatching(/\.part$/), expect.anything());
    land();
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(mockDisk.size).toBe(0);
  });

  it("keeps different remote files separate even when their URL suffixes match", async () => {
    const suffix = "x".repeat(100);
    const first = await ensureLocalAttachmentFile({ uri: `https://files.test/one?token=${suffix}`, token: "tok", fileName: "image.jpg" });
    const second = await ensureLocalAttachmentFile({ uri: `https://files.test/two?token=${suffix}`, token: "tok", fileName: "image.jpg" });
    expect(first).not.toBe(second);
  });

  it("redownloads a file that the operating system evicted from cache", async () => {
    const uri = "https://files.test/image.jpg";
    const local = await ensureLocalAttachmentFile({ uri, token: "tok" });
    mockDisk.delete(local);
    await ensureLocalAttachmentFile({ uri, token: "tok" });
    expect(downloadAttachmentFile).toHaveBeenCalledTimes(2);
  });

  it("never returns another account's cached local file from memory", async () => {
    const uri = "https://api.test/attachments/abc/file";
    await ensureLocalAttachmentFile({ uri, token: "tok" });
    mockGeneration++;
    expect(getCachedAttachmentFile(uri)).toBeNull();
  });

  it("shares concurrent downloads of the same attachment", async () => {
    const options = { uri: "https://files.test/image.jpg", token: "tok" };
    const [first, second] = await Promise.all([ensureLocalAttachmentFile(options), ensureLocalAttachmentFile(options)]);
    expect(first).toBe(second);
    expect(downloadAttachmentFile).toHaveBeenCalledTimes(1);
  });

  it("cancels the transfer only when every viewer waiting on it has closed", async () => {
    let transferSignal!: AbortSignal;
    jest.mocked(downloadAttachmentFile).mockImplementationOnce((_uri, _dest, _token, signal) => {
      transferSignal = signal!;
      return new Promise((_resolve, reject) => signal!.addEventListener("abort", () => reject(new Error("aborted"))));
    });
    const uri = "https://api.test/attachments/big/file";
    const card = new AbortController();
    const viewer = new AbortController();
    const fromCard = ensureLocalAttachmentFile({ uri, token: "tok", signal: card.signal });
    const fromViewer = ensureLocalAttachmentFile({ uri, token: "tok", signal: viewer.signal });
    await new Promise((resolve) => setTimeout(resolve, 0));

    card.abort();
    await expect(fromCard).rejects.toMatchObject({ name: "AbortError" });
    expect(transferSignal.aborted).toBe(false);

    viewer.abort();
    await expect(fromViewer).rejects.toMatchObject({ name: "AbortError" });
    expect(transferSignal.aborted).toBe(true);

    // The next viewer starts a fresh transfer instead of joining the canceled one.
    await expect(ensureLocalAttachmentFile({ uri, token: "tok" })).resolves.toContain("att-");
    expect(downloadAttachmentFile).toHaveBeenCalledTimes(2);
  });

  it("never cancels a share that is waiting on the same download", async () => {
    let finish!: () => void;
    let transferSignal!: AbortSignal;
    jest.mocked(downloadAttachmentFile).mockImplementationOnce((_uri, dest, _token, signal) => {
      transferSignal = signal!;
      return new Promise<void>((resolve) => { finish = () => { downloadWrites(dest); resolve(); }; });
    });
    const uri = "https://api.test/attachments/shared/file";
    const viewer = new AbortController();
    const fromViewer = ensureLocalAttachmentFile({ uri, token: "tok", signal: viewer.signal });
    const forShare = ensureLocalAttachmentFile({ uri, token: "tok" });
    viewer.abort();
    await expect(fromViewer).rejects.toMatchObject({ name: "AbortError" });
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(transferSignal.aborted).toBe(false);
    finish();
    await expect(forShare).resolves.toContain("att-");
  });

  it("keeps long filenames within native limits while preserving their extension", async () => {
    const result = await ensureLocalAttachmentFile({ uri: "https://files.test/long-name", token: "tok", fileName: `${"a".repeat(250)}.pdf` });
    expect(result.split("/").pop()!.length).toBeLessThan(256);
    expect(result.endsWith(".pdf")).toBe(true);
  });

  it.each(["reset", "new session"])("aborts an outstanding transfer on %s", async (event) => {
    let finish!: () => void;
    let transfer!: AbortSignal;
    jest.mocked(downloadAttachmentFile).mockImplementationOnce((_uri, dest, _token, signal) =>
      new Promise<void>((resolve) => {
        transfer = signal!;
        finish = () => { downloadWrites(dest); resolve(); };
      }));
    const uri = "https://files.test/late.jpg";
    const rejected = expect(ensureLocalAttachmentFile({ uri, token: "tok" })).rejects.toThrow();
    await new Promise((resolve) => setTimeout(resolve, 0));
    if (event === "reset") resetLocalAttachmentFileCache();
    else {
      mockGeneration++;
      getCachedAttachmentFile(uri);
    }
    expect(transfer.aborted).toBe(true);
    finish();
    await rejected;
  });

  it("removes a file when logout happens during the download", async () => {
    jest.mocked(downloadAttachmentFile).mockImplementationOnce(async (_uri, dest) => {
      downloadWrites(dest);
      mockGeneration++;
    });
    await expect(ensureLocalAttachmentFile({ uri: "https://files.test/late.jpg", token: "tok" }))
      .rejects.toThrow("Session changed");
    expect(mockDisk.size).toBe(0);
    expect(getCachedAttachmentFile("https://files.test/late.jpg")).toBeNull();
  });

  it("starts a fresh retry instead of reusing the copy on disk", async () => {
    const uri = "https://api.test/attachments/retry/file";
    const first = await ensureLocalAttachmentFile({ uri, token: "tok" });
    invalidateCachedAttachmentFile(uri);
    const retry = await ensureLocalAttachmentFile({ uri, token: "tok" });
    expect(retry).toBe(first);
    expect(downloadAttachmentFile).toHaveBeenCalledTimes(2);
    expect(getCachedAttachmentFile(uri)).toBe(retry);
  });

  // A Share waiting on the photo while the stage's Retry replaces its download: the Share gets
  // the fresh file, never the old one, and never an abort it did not cause.
  it("moves a caller off an invalidated download onto the fresh one", async () => {
    const uri = "https://api.test/attachments/retry/file";
    let finishOld!: () => void;
    let oldSignal!: AbortSignal;
    jest.mocked(downloadAttachmentFile).mockImplementationOnce((_uri, dest, _token, signal) => {
      oldSignal = signal!;
      return new Promise<void>((resolve) => { finishOld = () => { downloadWrites(dest); resolve(); }; });
    });
    const share = ensureLocalAttachmentFile({ uri, token: "tok" });
    await new Promise((resolve) => setTimeout(resolve, 0));
    invalidateCachedAttachmentFile(uri);
    expect(oldSignal.aborted).toBe(true);
    const retry = await ensureLocalAttachmentFile({ uri, token: "tok" });
    finishOld(); // The old transfer ignored its abort and finished anyway.
    await expect(share).resolves.toBe(retry);
    expect(getCachedAttachmentFile(uri)).toBe(retry);
    expect(mockDisk.has(retry)).toBe(true);
  });

  it("finishes obsolete promotion cleanup before publishing a replacement", async () => {
    const uri = "https://api.test/attachments/race/file";
    let finish!: () => void;
    jest.mocked(moveAsync).mockImplementationOnce(({ from, to }) => new Promise<void>((resolve) => {
      mockDisk.delete(from);
      downloadWrites(to);
      finish = resolve;
    }));
    const first = ensureLocalAttachmentFile({ uri, token: "tok" });
    await new Promise((resolve) => setTimeout(resolve, 0));
    invalidateCachedAttachmentFile(uri);
    const replacement = ensureLocalAttachmentFile({ uri, token: "tok" });
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(moveAsync).toHaveBeenCalledTimes(1);
    finish();
    const file = await replacement;
    await expect(first).resolves.toBe(file);
    expect(mockDisk.has(file)).toBe(true);
    expect(getCachedAttachmentFile(uri)).toBe(file);
  });

  // Review of #3190: a caller follows a replaced download only a few times, then reports the failure.
  it("gives up after following three replaced downloads", async () => {
    const uri = "https://api.test/attachments/churn/file";
    jest.mocked(downloadAttachmentFile).mockImplementation((_uri, _dest, _token, signal) => new Promise<void>((_resolve, reject) => {
      signal?.addEventListener("abort", () => reject(new Error("aborted")), { once: true });
    }));
    const share = ensureLocalAttachmentFile({ uri, token: "tok" });
    const failure = expect(share).rejects.toThrow();
    for (let retry = 0; retry < 3; retry++) {
      await new Promise((resolve) => setTimeout(resolve, 0));
      invalidateCachedAttachmentFile(uri);
    }
    await failure;
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(downloadAttachmentFile).toHaveBeenCalledTimes(3);
  });

  it("starts nothing for a caller that left before it asked", async () => {
    const controller = new AbortController();
    controller.abort();
    await expect(ensureLocalAttachmentFile({ uri: "https://api.test/attachments/left/file", token: "tok", signal: controller.signal }))
      .rejects.toMatchObject({ name: "AbortError" });
    expect(downloadAttachmentFile).not.toHaveBeenCalled();
  });

  it("still ends a caller's own wait on its own abort", async () => {
    const uri = "https://api.test/attachments/closed/file";
    jest.mocked(downloadAttachmentFile).mockImplementationOnce(() => new Promise<void>(() => {}));
    const controller = new AbortController();
    const viewer = ensureLocalAttachmentFile({ uri, token: "tok", signal: controller.signal });
    await new Promise((resolve) => setTimeout(resolve, 0));
    invalidateCachedAttachmentFile(uri);
    controller.abort();
    await expect(viewer).rejects.toMatchObject({ name: "AbortError" });
    // It left: it never joins (or starts) the replacement download a Retry would.
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(downloadAttachmentFile).toHaveBeenCalledTimes(1);
  });
});

describe("cache cleanup", () => {
  it("evicts older files in the same run and keeps an active viewer", async () => {
    const viewer = new AbortController();
    jest.mocked(downloadAttachmentFile).mockImplementation(async (_uri, path) => {
      mockDisk.set(path, { size: 10 * 1024 * 1024, mtime: nowSeconds() });
    });
    const opened = await ensureLocalAttachmentFile({ uri: "https://files.test/view", signal: viewer.signal });
    for (let i = 0; i < 24; i++) {
      await ensureLocalAttachmentFile({ uri: "https://files.test/doc" + i });
    }
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(mockDisk.size).toBe(20);
    expect(mockDisk.has(opened)).toBe(true);
    expect(getCachedAttachmentFile("https://files.test/doc0")).toBeNull();
    viewer.abort();
  });

  it("removes tracked cache files during sign-out cleanup", async () => {
    const uri = "https://files.test/logout.jpg";
    const dest = await ensureLocalAttachmentFile({ uri, token: "tok" });
    await clearLocalAttachmentFileCache();
    expect(mockDisk.has(dest)).toBe(false);
    expect(getCachedAttachmentFile(uri)).toBeNull();
  });

  it("removes prior-run attachment files without deleting unrelated files or directories", async () => {
    const oldFile = await ensureLocalAttachmentFile({ uri: "https://files.test/prior-run.pdf", token: "tok" });
    resetLocalAttachmentFileCache();
    const legacy = "file:///cache/att-https___files.test_legacy.pdf-legacy.pdf";
    mockDisk.set(legacy, { size: 1, mtime: nowSeconds() });
    mockDisk.set("file:///cache/cached-user.json", { size: 1, mtime: nowSeconds() });
    mockDisk.set("file:///cache/att-folder", { size: 0, mtime: nowSeconds(), dir: true });

    await clearLocalAttachmentFileCache();

    expect([...mockDisk.keys()].sort()).toEqual(["file:///cache/att-folder", "file:///cache/cached-user.json"]);
    expect(deleteAsync).toHaveBeenCalledWith(oldFile, { idempotent: true });
  });

  it("keeps a new session's files when its download completes during logout enumeration", async () => {
    mockDisk.set("file:///cache/att-prior-run.jpg", { size: 1, mtime: nowSeconds() });
    let finishListing!: (names: string[]) => void;
    jest.mocked(readDirectoryAsync).mockImplementationOnce(() => new Promise((resolve) => { finishListing = resolve; }));
    const cleanup = clearLocalAttachmentFileCache();
    mockGeneration++;
    const uri = "https://files.test/new-session.jpg";
    const freshFile = await ensureLocalAttachmentFile({ uri, token: "new-token" });
    finishListing(["att-prior-run.jpg", freshFile.split("/").pop()!]);

    await cleanup;

    expect(mockDisk.has("file:///cache/att-prior-run.jpg")).toBe(false);
    expect(mockDisk.has(freshFile)).toBe(true);
    expect(getCachedAttachmentFile(uri)).toBe(freshFile);
  });

  it("still removes remembered files when directory enumeration is unavailable", async () => {
    const file = await ensureLocalAttachmentFile({ uri: "https://files.test/remembered.jpg", token: "tok" });
    jest.mocked(readDirectoryAsync).mockRejectedValueOnce(new Error("Directory unavailable"));
    await clearLocalAttachmentFileCache();
    expect(deleteAsync).toHaveBeenCalledWith(file, { idempotent: true });
  });

  it("removes all cached variants when an attachment is deleted, even after a restart", async () => {
    const uri = "https://api.test/attachments/deleted/file";
    const original = await ensureLocalAttachmentFile({ uri, token: "tok" });
    const thumbnail = await ensureLocalAttachmentFile({ uri: `${uri}?w=300`, token: "tok" });
    resetLocalAttachmentFileCache();
    const unrelated = await ensureLocalAttachmentFile({ uri: "https://api.test/attachments/kept/file", token: "tok" });
    await removeCachedAttachmentFiles("deleted");
    expect(mockDisk.has(original)).toBe(false);
    expect(mockDisk.has(thumbnail)).toBe(false);
    expect(mockDisk.has(unrelated)).toBe(true);
    expect(getCachedAttachmentFile("https://api.test/attachments/kept/file")).toBe(unrelated);
  });

  it("does not restore a deleted attachment when its earlier download completes", async () => {
    const uri = "https://api.test/attachments/deleted/file";
    let finish!: () => void;
    jest.mocked(downloadAttachmentFile).mockImplementationOnce((_uri, dest) =>
      new Promise<void>((resolve) => { finish = () => { downloadWrites(dest); resolve(); }; }));
    const download = ensureLocalAttachmentFile({ uri, token: "tok" });
    const rejected = expect(download).rejects.toThrow("Attachment changed");
    await new Promise((resolve) => setTimeout(resolve, 0));
    await removeCachedAttachmentFiles("deleted");
    // Review of #3190: not aborted, which a waiter (a Library Share) read as no connection.
    expect(jest.mocked(downloadAttachmentFile).mock.calls.at(-1)?.[3]?.aborted).toBe(false);
    finish();
    await rejected;
    expect(getCachedAttachmentFile(uri)).toBeNull();
    expect(mockDisk.size).toBe(0);
  });
});

describe("share and save", () => {
  it("saves to the photo library when permission is granted", async () => {
    const result = await saveChatAttachmentToLibrary({
      uri: "http://127.0.0.1:8000/attachments/abc/file",
      token: "tok",
      fileName: "cat.jpg",
    });
    expect(result).toBe("saved");
    expect(MediaLibrary.Asset.create).toHaveBeenCalled();
  });

  it("hands the file itself to the share sheet, with its type for Android", async () => {
    (Platform as { OS: string }).OS = "android";
    await shareChatAttachment({ uri: "http://127.0.0.1:8000/attachments/abc/file", token: "tok", fileName: "cat.png" });
    expect(shareAsync).toHaveBeenCalledWith(expect.stringMatching(/^file:\/\/.*cat\.png$/), expect.objectContaining({ mimeType: "image/png" }));
    // Android's RN Share would send the cache path as text.
    expect(Share.share).not.toHaveBeenCalled();
  });

  it("shares a file under its own name, not the cache's", async () => {
    // The receiving app showed "att-6cc2e003043008e6-e3b0c442-edupilot-financial-model.xlsx" (S23).
    const legacy = jest.requireMock<{ copyAsync: jest.Mock; makeDirectoryAsync: jest.Mock }>("expo-file-system/legacy");
    await shareChatAttachment({
      uri: "http://127.0.0.1:8000/attachments/abc/file",
      token: "tok",
      fileName: "EduPilot financial model.xlsx",
    });
    const [shared, sheet] = jest.mocked(shareAsync).mock.calls.at(-1)!;
    expect(shared).toMatch(/^file:\/\/\/cache\/recall-share-\d+-\d+\/EduPilot%20financial%20model\.xlsx$/);
    // iOS: the sheet reads the type from ".xlsx" and titles it by the same name.
    expect(sheet).toEqual({ dialogTitle: "EduPilot financial model.xlsx" });
    expect(legacy.makeDirectoryAsync).toHaveBeenCalledWith(expect.stringMatching(/recall-share-/), { intermediates: true });
    expect(legacy.copyAsync).toHaveBeenCalledWith({ from: expect.stringMatching(/\/att-[^/]+$/), to: shared });
  });

  it.each([
    ["Amharic letters, 3 bytes each", `${"ሰላም".repeat(60)}.xlsx`, ".xlsx"],
    ["an emoji across the cut", `${"a".repeat(195)}😀.pdf`, ".pdf"],
  ])("shortens a long name (%s) before its extension, by whole characters, to fit a file name", async (_case, fileName, extension) => {
    await shareChatAttachment({ uri: "http://127.0.0.1:8000/attachments/abc/file", token: "tok", fileName });
    const shared = jest.mocked(shareAsync).mock.calls.at(-1)![0];
    const name = decodeURIComponent(shared.match(/^file:\/\/\/cache\/recall-share-\d+-\d+\/(.+)$/)![1]!);
    expect(name.endsWith(extension)).toBe(true);
    expect(fileName.startsWith(name.slice(0, -extension.length))).toBe(true);
    expect(new TextEncoder().encode(name).length).toBeLessThanOrEqual(200);
  });

  it("shares the cached file, and leaves no folder, when a named copy cannot be made", async () => {
    const legacy = jest.requireMock<{ copyAsync: jest.Mock; makeDirectoryAsync: jest.Mock }>("expo-file-system/legacy");
    legacy.copyAsync.mockRejectedValueOnce(new Error("disk full"));
    const warn = jest.spyOn(console, "warn").mockImplementation(() => {});
    await shareChatAttachment({ uri: "http://127.0.0.1:8000/attachments/abc/file", token: "tok", fileName: "cat.png" });
    expect(jest.mocked(shareAsync).mock.calls.at(-1)![0]).toMatch(/\/att-[^/]+cat\.png$/);
    expect(deleteAsync).toHaveBeenCalledWith(legacy.makeDirectoryAsync.mock.calls.at(-1)![0], { idempotent: true });
    warn.mockRestore();
  });

  it("deletes the named copy, and opens no sheet, when the account changes during the copy", async () => {
    const legacy = jest.requireMock<{ copyAsync: jest.Mock; makeDirectoryAsync: jest.Mock }>("expo-file-system/legacy");
    legacy.copyAsync.mockImplementationOnce(async () => {
      mockGeneration++;
    });
    await expect(shareChatAttachment({ uri: "https://api.test/attachments/abc/file", token: "tok", fileName: "cat.png" }))
      .rejects.toThrow("Session changed");
    expect(deleteAsync).toHaveBeenCalledWith(legacy.makeDirectoryAsync.mock.calls.at(-1)![0], { idempotent: true });
    expect(shareAsync).not.toHaveBeenCalled();
  });

  it("prefers the item's own content type over the file name's", async () => {
    await shareChatAttachment({
      uri: "http://127.0.0.1:8000/attachments/abc/file",
      token: "tok",
      fileName: "notes",
      contentType: "text/markdown; charset=utf-8",
    });
    expect(shareAsync).toHaveBeenCalledWith(expect.any(String), expect.objectContaining({ mimeType: "text/markdown" }));
  });

  it("falls back to a file url on iOS builds without expo-sharing", async () => {
    mockHasSharing = false;
    await shareChatAttachment({ uri: "http://127.0.0.1:8000/attachments/abc/file", token: "tok", fileName: "cat.jpg" });
    expect(Share.share).toHaveBeenCalledWith(expect.objectContaining({ url: expect.stringContaining("file://") }));
    expect(shareAsync).not.toHaveBeenCalled();
  });

  it("refuses to share a path as text on Android builds without expo-sharing", async () => {
    mockHasSharing = false;
    (Platform as { OS: string }).OS = "android";
    await expect(shareChatAttachment({ uri: "http://127.0.0.1:8000/attachments/abc/file", token: "tok" }))
      .rejects.toThrow("Sharing files needs an app update.");
    expect(Share.share).not.toHaveBeenCalled();
  });

  it("does not throw when the user dismisses the share sheet", async () => {
    jest.mocked(shareAsync).mockRejectedValueOnce(new Error("User did not share"));
    await expect(shareChatAttachment({ uri: "http://127.0.0.1:8000/attachments/abc/file", token: "tok", fileName: "cat.jpg" }))
      .resolves.toBeUndefined();
  });

  it("does not open a share sheet if the account changed while downloading", async () => {
    jest.mocked(downloadAttachmentFile).mockImplementationOnce(async (_uri, dest) => {
      downloadWrites(dest);
      mockGeneration++;
    });
    await expect(shareChatAttachment({ uri: "https://api.test/attachments/abc/file", token: "tok" }))
      .rejects.toThrow("Session changed");
    expect(shareAsync).not.toHaveBeenCalled();
    expect(Share.share).not.toHaveBeenCalled();
  });

  it("does not save to Photos after switching accounts during the permission prompt", async () => {
    jest.mocked(MediaLibrary.requestPermissionsAsync).mockImplementationOnce(async () => {
      mockGeneration++;
      return { granted: true } as MediaLibrary.PermissionResponse;
    });
    await expect(saveChatAttachmentToLibrary({ uri: "https://files.test/permission.jpg", token: "tok" }))
      .rejects.toThrow("Session changed");
    expect(MediaLibrary.Asset.create).not.toHaveBeenCalled();
  });

  it.each([
    ["a share", shareChatAttachment, true],
    ["a file's download", downloadChatAttachment, true],
    ["a save Photos refused", saveChatAttachmentToLibrary, false],
  ] as const)("says the sheet opened while it is still up: %s", async (_label, action, granted) => {
    if (!granted) jest.mocked(MediaLibrary.requestPermissionsAsync).mockResolvedValueOnce({ granted } as MediaLibrary.PermissionResponse);
    let close: () => void = () => {};
    jest.mocked(shareAsync).mockImplementationOnce(() => new Promise<void>((resolve) => { close = resolve; }));
    let ended = false;
    let opened: () => void = () => {};
    const sheet = new Promise<void>((resolve) => { opened = resolve; });
    const run = action({ uri: "https://api.test/attachments/sheet/file", token: "t", fileName: "cat.png", onSheet: opened })
      .then(() => { ended = true; });
    await sheet;
    expect(ended).toBe(false);
    while (!jest.mocked(shareAsync).mock.calls.length) await new Promise((resolve) => setTimeout(resolve, 0));
    close();
    await run;
  });

  it("does not reopen a failed share sheet when Photos permission is denied", async () => {
    jest.mocked(MediaLibrary.requestPermissionsAsync).mockResolvedValueOnce({ granted: false } as MediaLibrary.PermissionResponse);
    jest.mocked(shareAsync).mockRejectedValueOnce(new Error("Share unavailable"));
    await expect(saveChatAttachmentToLibrary({ uri: "https://files.test/share-failure", token: "tok" }))
      .rejects.toThrow("Share unavailable");
    expect(shareAsync).toHaveBeenCalledTimes(1);
  });

  // Photos refused, the photo went to the share sheet past the one-at-a-time guard: a share
  // already open there was refused on Android and the save said it failed.
  it("sends a refused save to the share sheet only when no other share is open", async () => {
    jest.mocked(MediaLibrary.requestPermissionsAsync).mockResolvedValueOnce({ granted: false } as MediaLibrary.PermissionResponse);
    let close: () => void = () => {};
    const open = shareOneAtATime(() => new Promise<void>((resolve) => { close = resolve; }));
    await expect(saveChatAttachmentToLibrary({ uri: "https://files.test/while-sharing.jpg", token: "tok" }))
      .rejects.toBeInstanceOf(ShareInProgressError);
    expect(shareAsync).not.toHaveBeenCalled();
    close();
    await open;
  });
});

it("cancels a pending share without canceling another viewer of that file", async () => {
  const uri = "https://files.test/cancel.jpg";
  const controller = new AbortController();
  let finish!: () => void;
  jest.mocked(downloadAttachmentFile).mockImplementationOnce(async (_uri, dest) => {
    await new Promise<void>((resolve) => { finish = resolve; });
    downloadWrites(dest);
  });
  const viewer = ensureLocalAttachmentFile({ uri });
  const sharing = shareChatAttachment({ uri, signal: controller.signal });
  await new Promise((resolve) => setTimeout(resolve, 0));
  controller.abort();
  await expect(sharing).rejects.toMatchObject({ name: "AbortError" });
  finish();
  await expect(viewer).resolves.toMatch(/^file:/);
  expect(shareAsync).not.toHaveBeenCalled();
});

it("keeps the destination through a sweep between the native move and its completion", async () => {
  const viewer = new AbortController();
  await ensureLocalAttachmentFile({ uri: "https://api.test/other", token: "tok", signal: viewer.signal });
  const move = jest.mocked(moveAsync).getMockImplementation()!;
  let checked = false;
  jest.mocked(moveAsync).mockImplementationOnce(async (args) => {
    await move(args);
    mockDisk.set(args.to, { size: 4, mtime: 0 });
    const stat = jest.mocked(getInfoAsync).getMockImplementation()!;
    jest.mocked(getInfoAsync).mockImplementation(async (path, options) => {
      if (path === args.to) checked = true;
      return stat(path, options);
    });
    viewer.abort();
    for (let i = 0; i < 10; i++) await new Promise(resolve => setTimeout(resolve, 0));
  });
  const uri = "https://api.test/publishing";
  const file = await ensureLocalAttachmentFile({ uri, token: "tok", fileName: "doc.pdf" });
  expect(checked).toBe(true);
  expect(mockDisk.has(file)).toBe(true);
  expect(getCachedAttachmentFile(uri)).toBe(file);
});
