import { useEffect, useState } from "react";
import { EncodingType, getInfoAsync, readAsStringAsync } from "expo-file-system/legacy";

import { useAccountSession } from "@/contexts/accountSession";
import { MAX_ATTACHMENT_BYTES } from "@/features/attachments/model/attachmentLimits";
import { ensureLocalAttachmentFile } from "@/features/attachments/model/downloadChatAttachment";
import {
  buildPdfPreviewHtml,
  PDF_LIBRARIES,
  pdfPreviewColors,
  type PdfSources,
} from "@/features/attachments/model/pdfPreviewHtml";
import { useTheme, type Theme } from "@/lib/theme/colors";
import { reportFailure } from "@/lib/sentry";
import { readVendorLibraries } from "@/lib/vendorAssets";
import { allowPdfPageNavigation, PDF_PAGE_ORIGIN_WHITELIST } from "@/lib/webView";

/** The PDF, downloaded into the cache: its path, never its bytes. */
type Downloaded = { uri: string; path: string; sources: PdfSources };
/** The viewer's page, built for one set of colours: the PDF is held only inside it, never beside it. */
type Page = { uri: string; colorKey: string; html: string | null };

type PdfPreview =
  | { status: "idle" | "failed" }
  | { status: "loading"; progress: number | null }
  | { status: "ready"; webViewKey: string; webViewProps: Record<string, unknown> };

/**
 * The PDF viewer's page (`AttachmentPdfViewer`, opened on tap). The PDF is downloaded
 * natively into the attachment cache, shared with Share, and the download stops when the
 * viewer closes. The WebView gets one page holding pdf.js and the PDF itself
 * (`source: { html }`): a PDF is untrusted content, so its page reads no file and has no
 * file access on either platform. The page is built as the file is read, and only it is
 * kept: a 10 MB PDF is about 13 MB of base64, and a second copy beside the page doubled
 * what the open viewer held (perf audit 2026-12-20). The download knows nothing of the
 * theme: a colour change builds the page again from the cached file, keeping the old page on
 * screen until the new one is ready, and never stops a download (review of #3166).
 */
export function usePdfPreview(options: {
  uri: string | null;
  fileName: string;
  enabled: boolean;
  /** Retry's count: a new attempt downloads again. */
  attempt?: number;
}): PdfPreview {
  const { uri, fileName, enabled, attempt } = options;
  const { account, getToken } = useAccountSession();
  const theme = useTheme();
  const [downloaded, setDownloaded] = useState<Downloaded | null>(null);
  const [page, setPage] = useState<Page | null>(null);
  // Which file the percent is for: another file's never shows under this one's spinner.
  const [progress, setProgress] = useState<{ uri: string; percent: number } | null>(null);
  const [failedUri, setFailedUri] = useState<string | null>(null);
  const colors = pdfPreviewColors(theme);
  const colorKey = `${colors.bg}|${colors.text}|${colors.danger}`;

  useEffect(() => {
    if (!enabled || !uri) return;
    const controller = new AbortController();
    setFailedUri(null);
    setProgress(null);
    void (async () => {
      try {
        const onProgress = (percent: number) => setProgress({ uri, percent });
        const path = await ensureLocalAttachmentFile({ uri, token: getToken(), fileName, signal: controller.signal, onProgress });
        if (controller.signal.aborted) return;
        // The page holds the whole file, as base64, in memory: no preview past the upload cap.
        const info = await getInfoAsync(path);
        if (info.exists && info.size > MAX_ATTACHMENT_BYTES) throw new Error("PDF too large to preview");
        const sources = await readVendorLibraries(PDF_LIBRARIES);
        if (!controller.signal.aborted) setDownloaded({ uri, path, sources });
      } catch {
        if (!controller.signal.aborted) setFailedUri(uri);
      }
    })();
    return () => {
      controller.abort();
      // A closed preview lets go of its copy of the PDF, and of the percent it reached: reopened,
      // the new transfer starts from nothing, never under the old one's "47%".
      setDownloaded(null);
      setPage(null);
      setProgress(null);
    };
  }, [enabled, uri, account, getToken, fileName, attempt]);

  // The viewer closing (or another file) ends this step in the same commit that stops the
  // download, before a read that lands then can build a page: it waits on `enabled` and `uri`
  // too, not only on the download being let go a render later (review of #3166).
  useEffect(() => {
    if (!downloaded || !enabled || downloaded.uri !== uri) return;
    let cancelled = false;
    void (async () => {
      try {
        const base64 = await readAsStringAsync(downloaded.path, { encoding: EncodingType.Base64 });
        // Closed, or the colours changed, while the file was read: no page is built.
        if (cancelled) return;
        const html = pageFor(base64, theme, downloaded.sources);
        setPage({ uri: downloaded.uri, colorKey, html });
      } catch (error) {
        reportFailure("pdf_preview", error);
        if (!cancelled) setFailedUri(downloaded.uri);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [downloaded, enabled, uri, theme, colorKey]);

  const current = page?.uri === uri ? page : null;

  if (!enabled || !uri) return { status: "idle" };
  if (failedUri === uri && !current) return { status: "failed" };
  if (!current) return { status: "loading", progress: progress?.uri === uri ? progress.percent : null };
  const { html } = current;
  if (html === null) return { status: "failed" };
  return {
    status: "ready",
    // The page's own colours: a theme change keeps the shown page until its new one is built.
    webViewKey: `${uri}|${current.colorKey}`,
    webViewProps: {
      onMessage: ({ nativeEvent }: { nativeEvent: { data: string } }) => {
        if (nativeEvent.data === "failed") {
          setPage((shown) => shown === current ? { ...current, html: null } : shown);
        }
      },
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

function pageFor(base64: string, theme: Theme, sources: PdfSources): string | null {
  try {
    return buildPdfPreviewHtml(base64, theme, sources);
  } catch {
    return null;
  }
}
