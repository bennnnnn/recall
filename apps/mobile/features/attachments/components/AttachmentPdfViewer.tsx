import { useMemo, useState } from "react";
import {
  ActivityIndicator,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { useTranslation } from "react-i18next";

import { MediaLoadRetry } from "@/features/attachments/components/MediaLoadRetry";
import { PreviewLostNote } from "@/components/rich/PreviewLostNote";
import { useWebViewRecovery } from "@/components/rich/useWebViewRecovery";
import {
  AttachmentViewerChrome,
  type AttachmentViewerProps,
} from "@/features/attachments/components/AttachmentViewerChrome";
import { usePdfPreview } from "@/features/attachments/hooks/usePdfPreview";
import { invalidateCachedAttachmentFile } from "@/features/attachments/model/downloadChatAttachment";
import { resolveAttachmentUri } from "@/features/attachments/model/attachmentUri";
import { isServerAttachmentUri } from "@/features/attachments/model/serverAttachmentUri";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { Type, Weight } from "@/lib/theme/type";
import { getPreviewWebView } from "@/lib/webView";

type Props = Omit<AttachmentViewerProps, "onShare"> & {
  onShare: (uri?: string) => void;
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

  const WebView = getPreviewWebView()?.Component;
  const [retry, setRetry] = useState({ id: attachmentId, local: localUri, attempt: 0 });
  const attempt = retry.id === attachmentId && retry.local === localUri ? retry.attempt : 0;
  const remoteUri = resolveAttachmentUri({ attachmentId, localUri: attempt && attachmentId ? null : localUri, path });
  const preview = usePdfPreview({
    attempt,
    uri: remoteUri,
    fileName: chrome.fileName,
    enabled: visible && Boolean(remoteUri),
  });
  // Each opening, and each file, starts with no losses counted: the viewer stays mounted.
  const recovery = useWebViewRecovery(visible && remoteUri ? remoteUri : "");

  return (
    <AttachmentViewerChrome
      {...chrome}
      onShare={() => chrome.onShare(remoteUri ?? undefined)}
      visible={visible}
      closeLabel={t("chat.pdf_close_a11y")}
      shareLabel={t("chat.pdf_share_a11y")}
    >
      <View style={[s.body, (preview.status !== "ready" || !WebView) && s.centered]}>
        {/* Closing: nothing under the sliding sheet (idle is no failure). */}
        {!visible && preview.status === "idle" ? null : preview.status === "loading" ? (
          <>
            <ActivityIndicator testID="pdf-loading" color={theme.primary} size="large" />
            {/* The percent's line is held from the start: the spinner stays put when it arrives. */}
            <View style={s.percentLine} testID="pdf-percent-line">
              {preview.progress !== null ? (
                <Text accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: preview.progress }} style={s.error}>
                  {t("chat.image_gen_percent", { percent: preview.progress })}
                </Text>
              ) : null}
            </View>
          </>
        ) : preview.status !== "ready" || !WebView ? (
          <>
            <Text style={s.error}>{t(preview.status === "password" ? "chat.pdf_password_required" : "chat.pdf_preview_failed")}</Text>
            {WebView && remoteUri && preview.status !== "password" ? (
              <MediaLoadRetry onRetry={() => {
                const retryUri = resolveAttachmentUri({ attachmentId, path }) ?? remoteUri;
                if (isServerAttachmentUri(retryUri)) invalidateCachedAttachmentFile(retryUri);
                setRetry({ id: attachmentId, local: localUri, attempt: attempt + 1 });
              }} />
            ) : null}
          </>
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
    error: { ...Type.callout, ...Weight.regular, color: t.textSecondary, paddingHorizontal: Space.lg, textAlign: "center" },
    percentLine: { minHeight: Type.callout.lineHeight },
  });
}
