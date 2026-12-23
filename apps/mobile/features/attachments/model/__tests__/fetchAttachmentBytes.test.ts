import { authorizeNativeTransfer, requestRaw } from "@/lib/api/client";
import { File } from "expo-file-system";
import { downloadAttachmentFile, fetchAttachmentBytes } from "@/features/attachments/model/fetchAttachmentBytes";
import { libraryActionMessage } from "@/features/attachments/model/attachmentErrors";
import { isServerUnreachable } from "@/lib/api/deadline";

jest.mock("@/lib/api/client", () => ({
  apiUrl: (path: string) => `https://api.test/v1${path}`,
  requestRaw: jest.fn(),
  // The real one refreshes on 401; here it attaches a fixed token and reports the status.
  authorizeNativeTransfer: jest.fn(async (token: string, send: (h: Record<string, string>) => Promise<number>) =>
    send({ Authorization: `Bearer ${token}` })),
}));

const mockFileRead = jest.fn();
let mockGeneration = 0;
const mockDownloadFile = jest.fn();
jest.mock("expo-file-system", () => ({
  File: Object.assign(jest.fn(), { downloadFileAsync: (...args: unknown[]) => mockDownloadFile(...args) }),
}));
jest.mock("@/lib/config", () => ({ getApiUrl: () => "https://api.test/v1" }));
jest.mock("@/lib/auth/session", () => ({
  getSessionGeneration: () => mockGeneration,
  requireTokenSession: jest.fn(),
  SessionChangedError: class extends Error { constructor() { super("Session changed"); } },
}));
const mockFetch = jest.fn();
const originalFetch = globalThis.fetch;
globalThis.fetch = mockFetch as unknown as typeof fetch;
const rawMock = requestRaw as jest.MockedFunction<typeof requestRaw>;
const bytes = new Uint8Array([1, 2, 3]).buffer;

beforeEach(() => {
  mockFetch.mockReset();
  rawMock.mockReset();
  mockGeneration = 0;
  mockFileRead.mockReset().mockResolvedValue(bytes);
  mockDownloadFile.mockReset().mockResolvedValue({});
  jest.mocked(File).mockImplementation((uri?: unknown) => ({ uri, arrayBuffer: mockFileRead }) as unknown as File);
});
afterAll(() => { globalThis.fetch = originalFetch; });

it("uses the shared authenticated request boundary for Recall attachments", async () => {
  rawMock.mockResolvedValueOnce({ ok: true, arrayBuffer: async () => bytes } as Response);
  await expect(fetchAttachmentBytes("https://api.test/v1/attachments/abc/file?download=1", "access"))
    .resolves.toBe(bytes);
  expect(rawMock).toHaveBeenCalledWith("/attachments/abc/file?download=1", "access", { signal: expect.any(AbortSignal) }, true, 30_000, true);
  expect(mockFetch).not.toHaveBeenCalled();
});

it.each([
  "https://external.test/v1/attachments/abc/file",
  "https://api.test.external.test/v1/attachments/abc/file",
  "https://api.test/v1-other/attachments/abc/file",
  "https://api.test/attachments/abc/file",
])("never sends credentials to a non-API attachment URI: %s", async (uri) => {
  mockFetch.mockResolvedValueOnce({ ok: true, arrayBuffer: async () => bytes } as Response);
  await expect(fetchAttachmentBytes(uri, "access")).resolves.toBe(bytes);
  expect(mockFetch).toHaveBeenCalledWith(uri, { signal: expect.any(AbortSignal) });
  expect(rawMock).not.toHaveBeenCalled();
});

it("surfaces rejected authorization without a separate signout or refresh flow", async () => {
  rawMock.mockResolvedValueOnce({ ok: false, status: 401 } as Response);
  await expect(fetchAttachmentBytes("https://api.test/v1/attachments/abc/file", "access"))
    .rejects.toThrow("Could not load attachment");
  expect(rawMock).toHaveBeenCalledTimes(1);
  expect(mockFetch).not.toHaveBeenCalled();
});


it.each(["file:///local.pdf", "content://picked/document/1"])("reads native URI via Expo File: %s", async (uri) => {
  await expect(fetchAttachmentBytes(uri, "access")).resolves.toBe(bytes);
  expect(mockFileRead).toHaveBeenCalledTimes(1);
  expect(mockFetch).not.toHaveBeenCalled();
});

it("rejects an attachment body that finishes after account change", async () => {
  rawMock.mockResolvedValueOnce({ ok: true, arrayBuffer: async () => { mockGeneration++; return bytes; } } as Response);
  await expect(fetchAttachmentBytes("https://api.test/v1/attachments/abc/file", "access"))
    .rejects.toThrow("Session changed");
});

it("passes a closed viewer's signal to the request", async () => {
  const controller = new AbortController();
  rawMock.mockReturnValueOnce(new Promise(() => {}));
  const pending = fetchAttachmentBytes("https://api.test/v1/attachments/abc/file", "access", controller.signal);
  controller.abort();
  await expect(pending).rejects.toMatchObject({ name: "AbortError" });
  expect(rawMock.mock.calls[0][2]?.signal?.aborted).toBe(true);
});

describe("downloadAttachmentFile", () => {
  it("lets cleanup follow a cancelled native download until its late write", async () => {
    let finish!: () => void;
    let partial = false;
    mockDownloadFile.mockImplementationOnce(() => new Promise<void>((resolve) => {
      finish = () => { partial = true; resolve(); };
    }));
    const controller = new AbortController();
    const cleanup = jest.fn((settled: Promise<void>) => settled.then(() => { partial = false; }));
    const pending = downloadAttachmentFile("https://api.test/v1/attachments/abc/file",
      "file:///cache/x.part", "access", controller.signal, undefined, cleanup);
    await Promise.resolve();
    controller.abort();
    await expect(pending).rejects.toMatchObject({ name: "AbortError" });
    expect(cleanup).toHaveBeenCalledTimes(1);
    finish();
    expect(partial).toBe(true);
    await cleanup.mock.results[0].value;
    expect(partial).toBe(false);
  });

  it("downloads a Recall attachment natively with the Bearer header", async () => {
    const controller = new AbortController();
    await downloadAttachmentFile("https://api.test/v1/attachments/abc/file", "file:///cache/att-a.part", "access", controller.signal);
    expect(mockDownloadFile).toHaveBeenCalledWith(
      "https://api.test/v1/attachments/abc/file",
      expect.objectContaining({ uri: "file:///cache/att-a.part" }),
      { headers: { Authorization: "Bearer access" }, idempotent: true, signal: expect.any(AbortSignal), onProgress: expect.any(Function) },
    );
  });

  it("ends a hung download after 30 seconds without new bytes", async () => {
    jest.useFakeTimers();
    try {
      let complete!: () => void;
      mockDownloadFile.mockReturnValueOnce(new Promise<void>((resolve) => { complete = resolve; }));
      const job = downloadAttachmentFile("https://external.test/file", "file:///cache/x", null);
      const failure = expect(job).rejects.toMatchObject({ name: "ServerUnreachableError" });
      const { signal, onProgress } = mockDownloadFile.mock.calls[0][2];
      await jest.advanceTimersByTimeAsync(20_000);
      onProgress({ bytesWritten: 10 });
      await jest.advanceTimersByTimeAsync(20_000);
      expect(signal.aborted).toBe(false);
      onProgress({ bytesWritten: 10 });
      await jest.advanceTimersByTimeAsync(10_000);
      await failure;
      expect(signal.aborted).toBe(true);
      complete();
    } finally {
      jest.useRealTimers();
    }
  });

  // Review of #3190: the native progress becomes a whole percent; an unknown total says nothing,
  // and neither do the first bytes, which may be an error body read before its status.
  it("reports the native download's progress as a whole percent", async () => {
    const percents: number[] = [];
    mockDownloadFile.mockImplementationOnce(async (_uri, _file, { onProgress }) => {
      onProgress({ bytesWritten: 100, totalBytes: 200 });
      onProgress({ bytesWritten: 50_000, totalBytes: 200_000 });
      onProgress({ bytesWritten: 60_000, totalBytes: -1 });
      onProgress({ bytesWritten: 199_000, totalBytes: 200_000 });
    });
    await downloadAttachmentFile("https://external.test/file", "file:///cache/x", null, undefined, (p) => percents.push(p));
    expect(percents).toEqual([25, 99]);
  });

  // A refused token's error body (written before its 401 is read) is no progress of the file,
  // and the retry's first bytes still count against the stall timer.
  it("shows no percent for a refused send, and counts its retry's bytes from the start", async () => {
    jest.useFakeTimers();
    try {
      const percents: number[] = [];
      jest.mocked(authorizeNativeTransfer).mockImplementationOnce(async (_token, send) => {
        const first = await send({});
        return first === 401 ? send({}) : first;
      });
      let retry: (p: object) => void = () => {};
      let finish = () => {};
      mockDownloadFile
        .mockImplementationOnce(async (_uri, _file, { onProgress }) => {
          onProgress({ bytesWritten: 60, totalBytes: 60 });
          throw new Error("Unable to download a file: response has status: 401");
        })
        .mockImplementationOnce((_uri, _file, { onProgress }) => new Promise<void>((resolve) => {
          retry = onProgress;
          finish = resolve;
        }));
      const job = downloadAttachmentFile("https://api.test/v1/attachments/abc/file", "file:///cache/x", "access", undefined, (p) => percents.push(p));
      // The retry's first bytes come 20 s after the refusal's: fewer than the refusal wrote, yet
      // new, so the stall timer starts again (counted from the refusal, it would end at 30 s).
      await jest.advanceTimersByTimeAsync(20_000);
      retry({ bytesWritten: 40, totalBytes: 100_000 });
      await jest.advanceTimersByTimeAsync(25_000);
      retry({ bytesWritten: 50_000, totalBytes: 100_000 });
      await jest.advanceTimersByTimeAsync(29_000);
      finish();
      await expect(job).resolves.toBeUndefined();
      expect(percents).toEqual([50]);
    } finally {
      jest.useRealTimers();
    }
  });

  it("never sends credentials to another host", async () => {
    await downloadAttachmentFile("https://external.test/v1/attachments/abc/file", "file:///cache/att-b.part", "access");
    expect(mockDownloadFile).toHaveBeenCalledWith(
      "https://external.test/v1/attachments/abc/file",
      expect.anything(),
      expect.objectContaining({ headers: {} }),
    );
  });

  it.each(["Unable to download a file: response has status: 404", "server returned HTTP 500"])(
    "turns a refused download into a plain error: %s",
    async (message) => {
      mockDownloadFile.mockRejectedValueOnce(new Error(message));
      await expect(downloadAttachmentFile("https://api.test/v1/attachments/abc/file", "file:///cache/x", "access"))
        .rejects.toThrow("Could not load attachment.");
    },
  );

  it("rethrows a cancel as it is", async () => {
    const abort = Object.assign(new Error("aborted"), { name: "AbortError" });
    mockDownloadFile.mockRejectedValueOnce(abort);
    await expect(downloadAttachmentFile("https://api.test/v1/attachments/abc/file", "file:///cache/x", "access"))
      .rejects.toBe(abort);
  });
});

/**
 * What expo-file-system 57 rejects with, read from its sources: iOS FileSystemDownload.swift
 * rejects every URLSession error as UnableToDownloadException (code ERR_UNABLE_TO_DOWNLOAD,
 * "Unable to download a file: " + localizedDescription, in the phone's language); Android
 * FileSystemDownload.kt lets OkHttp's IOException through, and expo-modules-core rejects it
 * as UnexpectedException (ERR_UNEXPECTED, its toString) inside FunctionCallException.
 */
/** expo-modules-core's CodedError (src/errors/CodedError.ts), the class both platforms reject with in JS. */
class CodedError extends Error {
  constructor(readonly code: string, message: string) {
    super(message);
  }
}
const ANDROID_CALL = "Call to function 'FileSystem.downloadFileAsync' has been rejected.\n→ Caused by: ";
const ios = (description: string) => new CodedError("ERR_UNABLE_TO_DOWNLOAD", `Unable to download a file: ${description}`);
const android = (code: string, cause: string) => new CodedError(code, `${ANDROID_CALL}${cause}`);
const t = (key: string) => key;

describe("a native download that got no answer", () => {
  it.each([
    ["iOS offline", ios("The Internet connection appears to be offline.")],
    ["iOS DNS", ios("A server with the specified hostname could not be found.")],
    ["iOS refused", ios("Could not connect to the server.")],
    ["iOS timeout", ios("The request timed out.")],
    ["iOS offline in French", ios("La connexion Internet semble être désactivée.")],
    ["Android offline", android("ERR_UNEXPECTED", 'java.net.UnknownHostException: Unable to resolve host "api.test": No address associated with hostname')],
    ["Android refused", android("ERR_UNEXPECTED", "java.net.ConnectException: Failed to connect to api.test/10.0.2.2:443")],
    ["Android timeout", android("ERR_UNEXPECTED", "java.net.SocketTimeoutException: timeout")],
    ["Android reset", android("ERR_UNEXPECTED", "java.net.SocketException: Connection reset")],
  ])("is Recall unreachable: %s", async (_label, native) => {
    mockDownloadFile.mockRejectedValueOnce(native);
    const error = await downloadAttachmentFile("https://api.test/v1/attachments/abc/file", "file:///cache/x", "access")
      .then(() => null, (failure: unknown) => failure);
    expect(isServerUnreachable(error)).toBe(true);
    expect(libraryActionMessage(error, "common.share_failed", t)).toBe("common.unreachable");
  });

  it.each([
    ["iOS 404", ios("response has status 404")],
    ["Android 403", android("ERR_UNABLE_TO_DOWNLOAD", "Unable to download a file: response has status: 403")],
  ])("never calls an answered status unreachable: %s", async (_label, native) => {
    mockDownloadFile.mockRejectedValueOnce(native);
    const error = await downloadAttachmentFile("https://api.test/v1/attachments/abc/file", "file:///cache/x", "access")
      .then(() => null, (failure: unknown) => failure);
    expect(error).toEqual(new Error("Could not load attachment."));
    expect(libraryActionMessage(error, "common.share_failed", t)).toBe("common.share_failed");
  });

  it.each([
    ["iOS no file", ios("no file url")],
    ["Android no body", android("ERR_UNABLE_TO_DOWNLOAD", "Unable to download a file: response body is null")],
    ["Android full disk", android("ERR_UNEXPECTED", "java.io.FileNotFoundException: /data/cache/x: open failed: ENOSPC (No space left on device)")],
    ["a file already there", new CodedError("ERR_DESTINATION_ALREADY_EXISTS", "Destination already exists")],
  ])("leaves a failure on the phone or after an answer as it is: %s", async (_label, native) => {
    mockDownloadFile.mockRejectedValueOnce(native);
    await expect(downloadAttachmentFile("https://api.test/v1/attachments/abc/file", "file:///cache/x", "access"))
      .rejects.toBe(native);
    expect(libraryActionMessage(native, "common.share_failed", t)).toBe("common.share_failed");
  });
});

describe("the body read's deadline", () => {
  afterEach(() => jest.useRealTimers());

  it("keeps reading a large body past 30 s on a slow link, and ends one that runs past its time", async () => {
    jest.useFakeTimers();
    let arrive: (value: ArrayBuffer) => void = () => {};
    const slow = () => ({
      ok: true,
      headers: { get: () => String(5 * 1024 * 1024) },
      arrayBuffer: () => new Promise<ArrayBuffer>((resolve) => { arrive = resolve; }),
    } as unknown as Response);
    rawMock.mockResolvedValueOnce(slow());
    const read = fetchAttachmentBytes("https://api.test/v1/attachments/abc/file", "access");
    await jest.advanceTimersByTimeAsync(60_000);
    arrive(bytes);
    await expect(read).resolves.toBe(bytes);

    rawMock.mockResolvedValueOnce(slow());
    const stalled = fetchAttachmentBytes("https://api.test/v1/attachments/abc/file", "access");
    const outcome = stalled.catch((error: unknown) => error);
    await jest.advanceTimersByTimeAsync(320_001);
    expect(isServerUnreachable(await outcome)).toBe(true);
    expect(rawMock.mock.calls.at(-1)?.[2]?.signal?.aborted).toBe(true);
  });
});
