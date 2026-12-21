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
import { readVendorLibraries } from "@/lib/vendorAssets";
import { allowPdfPageNavigation, PDF_PAGE_ORIGIN_WHITELIST } from "@/lib/webView";

/** The viewer's page, built once: the PDF is held only inside it, never beside it. */
type Loaded = { uri: string; html: string | null };

type PdfPreview =
  | { status: "idle" | "loading" | "failed" }
  | { status: "ready"; webViewKey: string; webViewProps: Record<string, unknown> };

/**
 * The PDF viewer's page (`AttachmentPdfViewer`, opened on tap). The PDF is downloaded
 * natively into the attachment cache, shared with Share, and the download stops when the
 * viewer closes. The WebView gets one page holding pdf.js and the PDF itself
 * (`source: { html }`): a PDF is untrusted content, so its page reads no file and has no
 * file access on either platform. The page is built as the file is read, and only it is
 * kept: a 10 MB PDF is about 13 MB of base64, and a second copy beside the page doubled
 * what the open viewer held (perf audit 2026-12-20).
 */
export function usePdfPreview(options: {
  uri: string | null;
  fileName: string;
  enabled: boolean;
  allPages: boolean;
}): PdfPreview {
  const { uri, fileName, enabled, allPages } = options;
  const { account, getToken } = useAccountSession();
  const theme = useTheme();
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [failedUri, setFailedUri] = useState<string | null>(null);

  useEffect(() => {
    if (!enabled || !uri) return;
    const controller = new AbortController();
    setFailedUri(null);
    void (async () => {
      try {
        const pdf = await ensureLocalAttachmentFile({ uri, token: getToken(), fileName, signal: controller.signal });
        // The page holds the whole file, as base64, in memory: no preview past the upload cap.
        const info = await getInfoAsync(pdf);
        if (info.exists && info.size > MAX_ATTACHMENT_BYTES) throw new Error("PDF too large to preview");
        const [base64, sources] = await Promise.all([
          readAsStringAsync(pdf, { encoding: EncodingType.Base64 }),
          readVendorLibraries(PDF_LIBRARIES),
        ]);
        if (!controller.signal.aborted) setLoaded({ uri, html: pageFor(base64, theme, allPages, sources) });
      } catch {
        if (!controller.signal.aborted) setFailedUri(uri);
      }
    })();
    return () => {
      controller.abort();
      // A closed preview lets go of its copy of the PDF.
      setLoaded(null);
    };
  }, [enabled, uri, account, getToken, fileName, theme, allPages]);

  const current = loaded?.uri === uri ? loaded : null;
  const colors = pdfPreviewColors(theme);
  const colorKey = `${colors.bg}|${colors.text}|${colors.danger}`;

  if (!enabled || !uri) return { status: "idle" };
  if (failedUri === uri && !current) return { status: "failed" };
  if (!current) return { status: "loading" };
  const { html } = current;
  if (html === null) return { status: "failed" };
  return {
    status: "ready",
    webViewKey: `${uri}|${colorKey}`,
    webViewProps: {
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

function pageFor(base64: string, theme: Theme, allPages: boolean, sources: PdfSources): string | null {
  try {
    return buildPdfPreviewHtml(base64, theme, allPages, sources);
  } catch {
    return null;
  }
}
