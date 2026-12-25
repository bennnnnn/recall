import { useCallback, useEffect, useMemo, useState } from "react";
import { getInfoAsync } from "expo-file-system/legacy";

import { pdfBridge } from "@/features/attachments/model/pdfBridge";
import { useAccountSession } from "@/contexts/accountSession";
import { MAX_ATTACHMENT_BYTES } from "@/features/attachments/model/attachmentLimits";
import { ensureLocalAttachmentFile, getCachedAttachmentFile, invalidateCachedAttachmentFile } from "@/features/attachments/model/downloadChatAttachment";
import {
  buildPdfPreviewHtml,
  PDF_LIBRARIES,
  pdfPreviewColors,
  type PdfSources,
} from "@/features/attachments/model/pdfPreviewHtml";
import { useTheme } from "@/lib/theme/colors";
import { readVendorLibraries } from "@/lib/vendorAssets";
import { allowPdfPageNavigation, PDF_PAGE_ORIGIN_WHITELIST } from "@/lib/webView";

type Loaded = { uri: string; account: string | null; pdf: string; size: number; signal: AbortSignal; sources: PdfSources };

type PdfPosition = { page: number; fraction: number };

/** Files remembered per viewer: enough for a session's reading, never every PDF opened. */
const MAX_POSITIONS = 20;

function positionOf(positions: Map<string, PdfPosition>, account: string | null, uri: string | null): PdfPosition {
  if (!uri) return { page: 1, fraction: 0 };
  const key = JSON.stringify([account, uri]);
  const kept = positions.get(key) ?? { page: 1, fraction: 0 };
  positions.delete(key); // Most recent last: the oldest goes first.
  positions.set(key, kept);
  if (positions.size > MAX_POSITIONS) positions.delete(positions.keys().next().value!);
  return kept;
}

type PdfPreview =
  | { status: "idle" | "loading" | "password" }
  | { status: "failed"; retry: () => void }
  | { status: "ready"; webViewKey: string; webViewProps: Record<string, unknown> };

/**
 * The PDF viewer's page (`AttachmentPdfViewer`, opened on tap). The PDF is
 * downloaded natively into the attachment cache, shared with Share, and the
 * download stops when the viewer closes. The download knows nothing of the
 * theme: a colour change builds the page again around the same cached file. The sandboxed viewer asks for the next chunk after decoding the
 * preceding one. It never gets a file URL or filesystem access.
 */
export function usePdfPreview(options: {
  uri: string | null;
  fileName: string;
  enabled: boolean;
}): PdfPreview {
  const { uri, fileName, enabled } = options;
  const { account, getToken } = useAccountSession();
  const theme = useTheme();
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  // Which file failed: a password-protected PDF's message never opens over the next file.
  const [failure, setFailure] = useState<{ uri: string; reason: "failed" | "password" } | null>(null);
  // Retry loads the file again from the start.
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt((count) => count + 1), []);
  // Where each file was left, by account and file: Library's viewer closes by clearing its uri,
  // and the same PDF reopened returns to that page (review of #3191). Only a file the viewer
  // opens takes a place: Library's closed viewer is handed every file it lists.
  const [positions] = useState(() => new Map<string, PdfPosition>());
  const position = useMemo(
    () => positionOf(positions, account, enabled ? uri : null),
    [positions, account, enabled, uri],
  );

  useEffect(() => {
    if (!enabled || !uri) return;
    const controller = new AbortController();
    setFailure(null);
    void (async () => {
      try {
        const pdf = await ensureLocalAttachmentFile({ uri, token: getToken(), fileName, signal: controller.signal });
        if (controller.signal.aborted) return;
        const info = await getInfoAsync(pdf);
        if (!info.exists || !info.size || info.size > MAX_ATTACHMENT_BYTES) throw new Error("Invalid PDF size");
        const sources = await readVendorLibraries(PDF_LIBRARIES);
        if (!controller.signal.aborted) setLoaded({ uri, account, pdf, size: info.size, sources, signal: controller.signal });
      } catch {
        if (!controller.signal.aborted) setFailure({ uri, reason: "failed" });
      }
    })();
    return () => {
      controller.abort();
      // A closed preview lets go of its copy of the PDF.
      setLoaded(null);
      // Nor does its failure outlive it: reopened, the file opens without the last error.
      setFailure(null);
    };
  }, [enabled, uri, account, getToken, fileName, attempt]);

  const current = loaded?.uri === uri && loaded.account === account ? loaded : null;
  const bridge = useMemo(
    () => current && pdfBridge(current, position, (reason) => {
      // Only the remote copy this viewer read can be stale. A password prompt
      // says nothing about the bytes, and local originals are never in the cache.
      if (reason === "failed" && getCachedAttachmentFile(current.uri) === current.pdf) {
        invalidateCachedAttachmentFile(current.uri);
      }
      setFailure({ uri: current.uri, reason });
    }),
    [current, position],
  );
  const colors = pdfPreviewColors(theme);
  const colorKey = `${colors.bg}|${colors.text}`;
  // The load checked the size, the only thing the page builder refuses.
  const html = useMemo(() => current && buildPdfPreviewHtml(current.size, theme, current.sources), [current, theme]);

  if (!enabled || !uri) return { status: "idle" };
  if (failure?.uri === uri) return failure.reason === "failed" ? { status: "failed", retry } : { status: "password" };
  if (!current || !html) return { status: "loading" };
  return {
    status: "ready",
    webViewKey: `${uri}|${colorKey}`,
    webViewProps: {
      ...bridge,
      // No allowFileAccess (react-native-webview leaves it off on Android), no
      // allowingReadAccessToURL (iOS loads the string with no file read access).
      source: { html },
      // Every navigation asks the guard, which keeps the page where it is and opens nothing.
      originWhitelist: PDF_PAGE_ORIGIN_WHITELIST,
      onShouldStartLoadWithRequest: allowPdfPageNavigation,
      // Android: window.open would load in a window the guard never sees.
      setSupportMultipleWindows: false,
      // iOS: a long press would preview, so load, a link.
      allowsLinkPreview: false,
    },
  };
}
