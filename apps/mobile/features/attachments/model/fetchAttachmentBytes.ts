import { File } from "expo-file-system";
import { recallAttachmentPath } from "@/features/attachments/model/attachmentUri";
import { attachmentSessionGuard } from "@/features/attachments/model/attachmentSession";
import { authorizeNativeTransfer, requestRaw } from "@/lib/api/client";
import { withTransferDeadline } from "@/features/attachments/model/transferDeadline";
import { abortError, serverUnreachableError, untilAborted } from "@/lib/api/deadline";

const HEADERS_MS = 30_000;
/** Fewer bytes may be an error body (a refused token's JSON, written before its status is read):
 * no percent is shown for them. */
const PERCENT_MIN_BYTES = 4096;
/** The slowest link a body read waits for (~128 kbps): a 5 MB file gets 5 minutes. */
const SLOWEST_BYTES_PER_SECOND = 16 * 1024;

/** The body's own deadline: never under the headers' 30 s, longer for a larger file. */
function bodyDeadlineMs(contentLength: number): number {
  return Math.max(HEADERS_MS, Math.ceil((contentLength / SLOWEST_BYTES_PER_SECOND) * 1000));
}

/**
 * Read an attachment into memory; for small files the screen shows as text. The headers
 * come within 30 s, and the body within a time its size allows (`bodyDeadlineMs`): one
 * fixed total cut a large file off on a slow link while its bytes were still arriving.
 */
export async function fetchAttachmentBytes(
  uri: string,
  token: string | null,
  signal?: AbortSignal,
): Promise<ArrayBuffer> {
  const requireCurrent = attachmentSessionGuard(token);
  if (uri.startsWith("file://") || uri.startsWith("content://")) {
    const bytes = await new File(uri).arrayBuffer();
    requireCurrent();
    return bytes;
  }
  const path = recallAttachmentPath(uri);
  const transfer = new AbortController();
  const cancel = () => transfer.abort();
  let timedOut = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const within = <T>(ms: number, work: Promise<T>) => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      timedOut = true;
      transfer.abort();
    }, ms);
    return untilAborted(work, transfer.signal);
  };
  signal?.addEventListener("abort", cancel, { once: true });
  if (signal?.aborted) transfer.abort();
  try {
    // External and local file URLs never receive Recall credentials. API
    // downloads share the same session fences and refresh policy as JSON/SSE.
    const stop = transfer.signal;
    const response = await within(HEADERS_MS, path
      ? requestRaw(path, token, { signal: stop }, true, HEADERS_MS, true)
      : fetch(uri, { signal: stop }));
    if (!response.ok) throw new Error("Could not load attachment.");
    const size = Number(response.headers?.get("content-length")) || 0;
    const bytes = await within(bodyDeadlineMs(size), response.arrayBuffer());
    requireCurrent();
    return bytes;
  } catch (error) {
    throw timedOut ? serverUnreachableError() : error;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", cancel);
  }
}

const HTTP_STATUS = /status:? (\d{3})|HTTP (\d{3})/;

/** The native module reports a refused download only in its message. */
function failedStatus(error: unknown): number | null {
  const match = error instanceof Error ? HTTP_STATUS.exec(error.message) : null;
  return match ? Number(match[1] ?? match[2]) : null;
}

/**
 * The download's own reasons, all after the server answered (or with nothing to fetch):
 * a status, no HTTP response, no file, no body (expo-file-system 57, FileSystemDownload.swift/.kt).
 */
const ANSWERED = /Unable to download a file: (response has status|no response|no file url|response body is null)/;
/** OkHttp's failures with no answer, by Java class name (never translated): DNS, refused, reset, timeouts. */
const JAVA_NO_ANSWER =
  /\bjava\.(?:net\.(?:UnknownHost|Connect|NoRouteToHost|SocketTimeout|PortUnreachable|Socket)|io\.InterruptedIO)Exception\b/;

/**
 * The native download got no answer from the server: offline, DNS, a refused or dropped
 * connection, a timeout. fetch's wording (`isServerUnreachable`) never matches it, so a
 * Library share offline showed the action's own line. Read from expo-file-system 57:
 * - iOS rejects every URLSession error as `ERR_UNABLE_TO_DOWNLOAD`, "Unable to download a
 *   file: " + the error's localizedDescription, in the phone's language ("The Internet
 *   connection appears to be offline."); so the code is read, not the words.
 * - Android passes OkHttp's IOException on, which expo-modules-core wraps as
 *   `ERR_UNEXPECTED`, "…→ Caused by: java.net.UnknownHostException: …".
 * A status the server answered (404, 403) is `ERR_UNABLE_TO_DOWNLOAD` "response has status"
 * on both, and is never this.
 */
function noAnswer(error: unknown): boolean {
  if (!(error instanceof Error)) return false;
  const code = (error as { code?: unknown }).code;
  if (code === "ERR_UNABLE_TO_DOWNLOAD") return !ANSWERED.test(error.message);
  if (code === "ERR_UNEXPECTED") return JAVA_NO_ANSWER.test(error.message);
  return false;
}

/**
 * Stream an attachment straight to `dest` natively: the bytes never cross
 * into JavaScript. Recall URLs get the Bearer header (refreshed like fetch);
 * any other URL is downloaded without credentials. No answer from the server
 * rejects with `serverUnreachableError()`, worded by `isServerUnreachable`.
 */
export async function downloadAttachmentFile(
  uri: string,
  dest: string,
  token: string | null,
  signal?: AbortSignal,
  onProgress?: (percent: number) => void,
  onAbandoned?: (settled: Promise<void>) => void,
): Promise<void> {
  return withTransferDeadline(signal, async (stop, advance) => {
    // Bytes of a refused send (its error body): the stall timer counts on past them, never the percent.
    let carried = 0;
    const send = async (headers: Record<string, string>): Promise<number> => {
      let written = 0;
      try {
        if (stop.aborted) throw abortError();
        await File.downloadFileAsync(uri, new File(dest), {
          headers, idempotent: true, signal: stop,
          onProgress: ({ bytesWritten, totalBytes }) => {
            written = Math.max(written, bytesWritten);
            if (!advance(carried + bytesWritten) || totalBytes <= 0 || bytesWritten < PERCENT_MIN_BYTES) return;
            onProgress?.(Math.min(100, Math.floor(100 * bytesWritten / totalBytes)));
          },
        });
        return 200;
      } catch (error) {
        const status = failedStatus(error);
        if (status === null) throw noAnswer(error) ? Object.assign(serverUnreachableError(), { cause: error }) : error;
        carried += written;
        return status;
      }
    };
    const status = recallAttachmentPath(uri) ? await authorizeNativeTransfer(token, send) : await send({});
    if (status !== 200) throw new Error("Could not load attachment.");
  }, undefined, undefined, onAbandoned);
}
