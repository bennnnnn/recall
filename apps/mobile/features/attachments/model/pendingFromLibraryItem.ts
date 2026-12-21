import type { AttachmentListItem } from "@/lib/api";
import type { AttachmentKind, PendingAttachment } from "@/features/attachments/model/attachments";
import { resolveAttachmentUri } from "@/features/attachments/model/attachmentUri";
import { ensureLocalAttachmentFile } from "@/features/attachments/model/downloadChatAttachment";
import { attachmentSessionGuard } from "@/features/attachments/model/attachmentSession";
import { galleryFileName } from "@/features/attachments/model/gallery";
import { pastedTextPreview } from "@/features/attachments/model/pastedText";
import { charCount } from "@/lib/charCount";
import { copyIntoCache } from "@/features/attachments/model/composerFileCopy";
import { adoptLocalCopy, discardLocalCopy } from "@/features/attachments/model/localAttachmentFile";
import { File } from "expo-file-system";

/** Images and pastes need their bytes in the composer. Documents travel by server id. */
export async function pendingFromLibraryItem(
  item: Pick<AttachmentListItem, "id" | "content_type" | "original_filename" | "download_url"> &
    Partial<Pick<AttachmentListItem, "source" | "pasted">>,
  token: string | null,
): Promise<PendingAttachment> {
  const requireCurrent = attachmentSessionGuard(token);
  const fileName = galleryFileName(item.content_type, item.original_filename, item.source);
  const kind: AttachmentKind = item.content_type.startsWith("image/") ? "image" : "file";
  const remoteUri = resolveAttachmentUri({
    attachmentId: item.id,
    path: item.download_url,
  });
  if (!remoteUri) {
    throw new Error("Could not attach");
  }
  if (kind === "file" && !item.pasted) {
    requireCurrent();
    return { localUri: remoteUri, contentType: item.content_type, fileName, kind, existingAttachmentId: item.id };
  }
  // A cache sweep may start as soon as the download finishes. Hold the source
  // until the draft owns an independent file, including for a rejected send.
  const reader = new AbortController();
  let localUri: string | undefined;
  try {
    const cached = await ensureLocalAttachmentFile({ uri: remoteUri, token, fileName, signal: reader.signal });
    requireCurrent();
    const copy = await copyIntoCache(new File(cached), fileName);
    localUri = copy.uri;
    adoptLocalCopy(localUri);
    requireCurrent();
    const text = item.pasted ? await copy.text() : null;
    requireCurrent();
    return {
      localUri, contentType: item.content_type, fileName, kind, existingAttachmentId: item.id,
      ...(text !== null ? { pasted: { chars: charCount(text), preview: pastedTextPreview(text) } } : {}),
    };
  } catch (error) {
    discardLocalCopy(localUri);
    throw error;
  } finally {
    reader.abort();
  }
}
