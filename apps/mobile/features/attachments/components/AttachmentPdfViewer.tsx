import { useMemo, useState } from "react";
import {
  ActivityIndicator,
  StyleSheet,
  View,
} from "react-native";
import { useTranslation } from "react-i18next";

import { PreviewLostNote } from "@/components/rich/PreviewLostNote";
import { useWebViewRecovery } from "@/components/rich/useWebViewRecovery";
import {
  AttachmentViewerChrome,
  type AttachmentViewerProps,
} from "@/features/attachments/components/AttachmentViewerChrome";
import { usePdfPreview } from "@/features/attachments/hooks/usePdfPreview";
import { resolveAttachmentUri } from "@/features/attachments/model/attachmentUri";
import { Theme, useTheme } from "@/lib/theme/colors";
import { getPreviewWebView } from "@/lib/webView";
import { StateView } from "@/ui/feedback/StateView";

type Props = AttachmentViewerProps & {
  attachmentId?: string | null;
  localUri?: string | null;
  path?: string | null;
};

/**
 * Every page of the PDF, drawn as it scrolls into view. Closing stops the download. The page
 * holds the whole file and draws every page, the heaviest page the app loads: when the system
 * ends its web process, the dead view is replaced (Android's WebView "can't be used, and
 * should be removed"), as every preview card's is (`useWebViewRecovery`).
 */
export function AttachmentPdfViewer({ visible, attachmentId, localUri, path, ...chrome }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeViewerStyles(theme), [theme]);

  // Retry reads the server's copy: the phone may have cleared the one picked to send.
  const [fromServer, setFromServer] = useState(false);
  const remoteUri = useMemo(
    () => resolveAttachmentUri({ attachmentId, localUri: fromServer && attachmentId ? null : localUri, path }),
    [attachmentId, localUri, path, fromServer],
  );

  const WebView = getPreviewWebView()?.Component;
  const preview = usePdfPreview({
    uri: remoteUri,
    fileName: chrome.fileName,
    enabled: visible && Boolean(remoteUri),
  });
  // Each opening, and each file, starts with no losses counted: the viewer stays mounted.
  const recovery = useWebViewRecovery(visible && remoteUri ? remoteUri : "");

  return (
    <AttachmentViewerChrome
      {...chrome}
      visible={visible}
      closeLabel={t("chat.pdf_close_a11y")}
      shareLabel={t("chat.pdf_share_a11y")}
    >
      <View style={[s.body, (preview.status !== "ready" || !WebView) && s.centered]}>
        {/* Closing: nothing under the sliding sheet (idle is no failure). */}
        {!visible && preview.status === "idle" ? null : preview.status === "loading" ? (
          <ActivityIndicator testID="pdf-loading" color={theme.primary} size="large" />
        ) : preview.status !== "ready" || !WebView ? (
          <StateView
            variant="error"
            message={t(preview.status === "password" ? "chat.pdf_password_required" : "chat.pdf_preview_failed")}
            onRetry={preview.status === "failed" ? () => {
              setFromServer(true);
              preview.retry();
            } : undefined}
          />
        ) : recovery.lost ? (
          <PreviewLostNote onRetry={recovery.retry} style={s.lost} />
        ) : (
          <WebView
            key={`${preview.webViewKey}|${recovery.mount}`}
            {...preview.webViewProps}
            {...recovery.handlers}
            style={s.webview}
            javaScriptEnabled
          />
        )}
      </View>
    </AttachmentViewerChrome>
  );
}

function makeViewerStyles(t: Theme) {
  return StyleSheet.create({
    body: { flex: 1 },
    // Only the spinner and the error are centered: centered, react-native-webview's
    // container shrinks to its content and the pages inside it lay out 0 wide.
    centered: { alignItems: "center", justifyContent: "center" },
    webview: { flex: 1, width: "100%", backgroundColor: t.bg },
    lost: { flex: 1 },
  });
}
