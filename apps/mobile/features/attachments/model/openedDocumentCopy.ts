import { File } from "expo-file-system";

import { AttachmentError } from "@/features/attachments/model/attachmentErrors";
import { MAX_ATTACHMENT_BYTES, MAX_PICKED_IMAGE_BYTES } from "@/features/attachments/model/attachmentLimits";
import { assetToPending, normalizeContentType, type PendingAttachment } from "@/features/attachments/model/attachments";
import { copyIntoCache } from "@/features/attachments/model/composerFileCopy";
import { extensionForContentType } from "@/features/attachments/model/gallery";
import { boundedPickerCopy } from "@/features/attachments/model/pickerCopy";

/** What Android's module read beside the URI, off the JS thread: a content URI carries none of it. */
export type OpenedFileInfo = { name?: string; size?: number; type?: string };

function lastSegment(uri: string): string {
  const path = uri.split(/[?#]/)[0] ?? "";
  const segment = path.slice(path.lastIndexOf("/") + 1);
  try {
    return decodeURIComponent(segment);
  } catch (error) {
    // A malformed escape: the name as it was written.
    if (error instanceof URIError) return segment;
    throw error;
  }
}

/**
 * The name the composer shows and the upload carries: the other app's (Android), else
 * the file's own (iOS names its Inbox copy after the original). Never a path.
 */
export function openedFileName(uri: string, name: string | undefined, contentType: string): string {
  const given = (name?.trim() || lastSegment(uri)).replace(/[\\/]/g, "_").trim();
  // For a name that has none (an Android provider's "1000123").
  const extension = extensionForContentType(contentType);
  if (!given) return `file-${Date.now()}${extension ? `.${extension}` : ""}`;
  return extension && !/\.[a-z0-9]+$/i.test(given) ? `${given}.${extension}` : given;
}

/** A size, or 0 when it is unknown, so the copy is checked instead. */
function knownSize(size: number | undefined): number {
  return size !== undefined && Number.isSafeInteger(size) && size > 0 ? size : 0;
}

/**
 * The size and type before the copy. A `content:` URI's come from Android's module, which
 * asked the provider off the JS thread: expo-file-system's `exists` opens the stream, and its
 * `size` reads a provider that gives none to the end, both on the thread that asks. iOS's
 * file is a local one, asked here.
 */
function facts(source: File, uri: string, info: OpenedFileInfo): { size: number; type: string } {
  if (/^content:/i.test(uri)) return { size: knownSize(info.size), type: info.type ?? "" };
  try {
    if (!source.exists) throw new AttachmentError("unreadable");
    return { size: knownSize(source.size), type: source.type || "" };
  } catch (error) {
    throw error instanceof AttachmentError ? error : new AttachmentError("unreadable");
  }
}

/**
 * A file another app opened in Raylem, as a composer attachment: copied into the cache as the
 * attach button's pick is (Android's module streams a content URI and stops at the limit), then
 * prepared and checked as one (`assetToPending`). One larger than the API takes is refused
 * before it is copied when its size is known, and after otherwise; a photo has the room a
 * picked one has, as it is shrunk first. A refused copy is deleted.
 */
export async function copyOpenedDocument(uri: string, info: OpenedFileInfo = {}): Promise<PendingAttachment> {
  const source = new File(uri);
  const { size, type } = facts(source, uri, info);
  const fileName = openedFileName(uri, info.name, type);
  const contentType = normalizeContentType(type, fileName);
  const image = contentType.startsWith("image/");
  const limit = image ? MAX_PICKED_IMAGE_BYTES : MAX_ATTACHMENT_BYTES;
  if (size > limit) throw new AttachmentError("too_large", limit);
  const copy = /^content:/i.test(uri) ? boundedPickerCopy() : null;
  const localUri = copy
    ? await copy({ uri, size, name: fileName }, image)
    : (await copyIntoCache(source, fileName)).uri;
  return assetToPending({ uri: localUri, contentType, fileName });
}
