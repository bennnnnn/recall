import { useMemo, useState } from "react";

import { attachmentRequestHeaders } from "@/features/attachments/model/attachmentUri";
import { getCachedAttachmentFile } from "@/features/attachments/model/downloadChatAttachment";
import type { AttachmentViewerImage } from "@/features/attachments/model/imageViewer";

type Options = {
  item: AttachmentViewerImage;
  token: string | null;
  remoteUri: string | null;
  /** The local copy the viewer downloads, once it is ready. */
  cachedUri: string | null;
  sessionGeneration: number;
  attempt: number;
};

/**
 * Where the viewer's photo is drawn from. What it first loaded from stays: the local copy, ready
 * a moment later, is the same picture, and swapping to it blinked on every first opening. A
 * chat bubble's small preview does not stay: the full photo takes its place in the same image.
 */
export function usePhotoSource({ item, token, remoteUri, cachedUri, sessionGeneration, attempt }: Options) {
  /** One mounted image per photo, account and try. */
  const photoKey = `${remoteUri ?? item.localUri ?? ""}|${item.previewUri ?? ""}|${sessionGeneration}:${attempt}`;
  const [loaded, setLoaded] = useState<{ key: string; uri: string } | null>(null);
  const displayUri =
    (loaded?.key === photoKey ? loaded.uri : null) ||
    cachedUri ||
    (remoteUri ? getCachedAttachmentFile(remoteUri) : null) ||
    item.localUri ||
    item.previewUri ||
    remoteUri;

  const source = useMemo(() => {
    if (!displayUri) return null;
    const headers = attachmentRequestHeaders(displayUri, token);
    if (!Object.keys(headers).length) return { uri: displayUri };
    return {
      uri: displayUri,
      headers,
      // Authenticated attachment URLs can be identical across accounts.
      // Scope expo-image's disk cache to the current session, and let Retry
      // bypass a possibly corrupt cached response without leaking file keys.
      cacheKey: `attachment:${sessionGeneration}:${attempt}:${displayUri}`,
    };
  }, [attempt, displayUri, sessionGeneration, token]);

  /** The Library tile's image, from its cache, until the photo loads. */
  const thumbnail = useMemo(
    () => item.thumbnailUri
      ? { uri: item.thumbnailUri, headers: attachmentRequestHeaders(item.thumbnailUri, token) }
      : undefined,
    [item.thumbnailUri, token],
  );

  const onPhotoLoaded = () => {
    if (displayUri && !(remoteUri && displayUri === item.previewUri)) setLoaded({ key: photoKey, uri: displayUri });
  };
  return { photoKey, source, thumbnail, onPhotoLoaded };
}
