/**
 * A file's PUT to its presigned storage URL, by the system's own upload (expo-file-system's
 * `File.upload`, in Expo Go and native builds alike since SDK 58): it reads the file
 * itself, says how far it has got, and stops on Cancel.
 *
 * It ran as one `fetch` of the whole file under a 120 s total timer, which a 10 MB PDF
 * could not beat below about 0.7 Mbps. An upload now fails only when it stalls: no
 * progress for `UPLOAD_STALL_MS`, however long the whole file takes.
 */
import { withTransferDeadline } from "@/features/attachments/model/transferDeadline";
import { File, UploadType } from "expo-file-system";

import type { AttachmentTransfer, UploadTarget } from "@/features/attachments/api";
import { AttachmentError, UploadCancelledError } from "@/features/attachments/model/attachmentErrors";
import { getSessionGeneration, SessionChangedError } from "@/lib/auth/session";

/** No byte sent (or no answer after the last one) for this long: the upload has stalled. */
const UPLOAD_STALL_MS = 30_000;

type StorageUpload = AttachmentTransfer & {
  /** The wait ended (Cancel, a stall) while the system's own transfer had not: when it settles. */
  onAbandoned?: (settled: Promise<void>) => void;
  url: string;
  localUri: string;
  headers: Record<string, string>;
  stallMs?: number;
};

/** PUTs the file; resolves with the storage's HTTP status. */
async function putFileToStorage({
  url,
  localUri,
  headers,
  onProgress,
  onAbandoned,
  signal,
  stallMs = UPLOAD_STALL_MS,
}: StorageUpload): Promise<number> {
  try {
    const result = await withTransferDeadline(signal, (stop, advance) => new File(localUri).upload(url, {
      httpMethod: "PUT",
      uploadType: UploadType.BINARY_CONTENT,
      headers,
      signal: stop,
      onProgress: ({ bytesSent, totalBytes }) => {
        if (advance(bytesSent) && totalBytes > 0) onProgress?.(bytesSent / totalBytes);
      },
    }), stallMs, () => new AttachmentError("upload_failed"), onAbandoned);
    return result.status;
  } catch (error) {
    if (signal?.aborted) throw new UploadCancelledError();
    throw error;
  }
}

/** The file at `localUri` to its presigned storage URL, never with Recall's credentials. */
export async function uploadAttachmentFile(
  target: UploadTarget,
  contentType: string,
  localUri: string,
  transfer: AttachmentTransfer = {},
  onAbandoned?: (settled: Promise<void>) => void,
): Promise<void> {
  const url = new URL(target.upload_url);
  if (url.protocol !== "https:" || url.username || url.password) {
    throw new AttachmentError("upload_failed");
  }
  const generation = getSessionGeneration();
  const status = await putFileToStorage({
    url: url.toString(),
    localUri,
    headers: { "Content-Type": contentType, ...target.headers },
    ...transfer,
    onAbandoned,
  });
  if (generation !== getSessionGeneration()) throw new SessionChangedError();
  if (status < 200 || status >= 300) throw new AttachmentError("upload_failed");
}
