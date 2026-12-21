/**
 * Chemistry structure — SMILES rendered via vendored SmilesDrawer in a
 * sandboxed WebView (same offline/CSP pattern as Mermaid).
 */
import { useCallback, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { ActivityIndicator, StyleSheet, Text, View } from "react-native";

import { CopyButton } from "@/components/CopyButton";
import { MoleculeCaption, MoleculeNote } from "@/components/rich/MoleculeChrome";
import { useFenceRefused } from "@/components/rich/useFenceRefused";
import { PreviewLostNote } from "@/components/rich/PreviewLostNote";
import { usePreviewPage } from "@/components/rich/usePreviewPage";
import { imageLabelProps } from "@/components/rich/imageLabel";
import { VisualCard } from "@/components/rich/VisualCard";
import { useInlineWebView } from "@/components/rich/useInlineWebView";
import { parseChemistryFence } from "@/lib/chemistry/fence";
import {
  readSmilesDrawerError,
  SMILES_DRAWER_PAGE,
  smilesDrawerConfig,
  type SmilesDrawerError,
} from "@/lib/chemistry/smilesDrawerHtml";
import { CODE_FACE } from "@/lib/theme/fonts";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";
import { getPreviewWebView } from "@/lib/webView";

type Props = { content: string };

const PREVIEW_HEIGHT = 160;

const ERROR_KEY: Record<SmilesDrawerError, string> = {
  unavailable: "rich.chemistry_renderer_unavailable",
  render: "rich.chemistry_invalid",
};

/**
 * 2D SMILES preview without card chrome — used by ChemistryBlock and MoleculeCard, each
 * naming its fence for a structure the drawer refuses.
 */
export function Chemistry2DView({
  smiles,
  fence,
  name,
  hidden = false,
}: {
  smiles: string;
  fence: "chemistry" | "molecule";
  /** Under another view (the 3D one): it holds no WebView while it cannot be seen. */
  hidden?: boolean;
  /** What a screen reader calls the drawing: the molecule's name, else its SMILES. */
  name?: string | null;
}) {
  const theme = useTheme();
  const { t } = useTranslation();
  const s = useMemo(() => makeStyles(theme), [theme]);
  // Keyed by the SMILES it failed on, so a new structure starts clean without an effect.
  const [failure, setFailure] = useState<{ smiles: string; code: SmilesDrawerError } | null>(null);

  const handleWebViewMessage = useCallback(
    (event: { nativeEvent: { data?: string } }) => {
      const code = readSmilesDrawerError(event.nativeEvent.data);
      if (code) setFailure({ smiles, code });
    },
    [smiles],
  );

  const config = useMemo(() => smilesDrawerConfig(smiles, theme), [smiles, theme]);
  const previewWebView = getPreviewWebView();
  const WebView = previewWebView?.Component;
  const canRenderInline = previewWebView?.mode === "rnc" && Boolean(smiles);
  const preview = usePreviewPage(SMILES_DRAWER_PAGE, config, {
    active: Boolean(WebView) && canRenderInline,
    onMessage: handleWebViewMessage,
  });
  const drawError = failure?.smiles === smiles ? failure.code : null;
  // The error box replaces the WebView's view: a drawing that failed holds no slot.
  const { canMount, onLoaded, placeRef } = useInlineWebView(
    Boolean(WebView) && canRenderInline && preview.status === "ready" && !hidden && !drawError,
  );
  const renderError = drawError ?? (preview.status === "failed" ? "unavailable" : null);
  useFenceRefused(fence, smiles, drawError === "render", undefined, "draw_failed");

  if (preview.status === "lost") return <PreviewLostNote onRetry={preview.retry} />;
  if (renderError) {
    return (
      <View style={s.previewBox}>
        <Icon name="alert-circle" size={IconSize.sm} color={theme.danger} />
        <Text style={[s.previewText, { color: theme.danger }]}>{t(ERROR_KEY[renderError])}</Text>
      </View>
    );
  }
  if (canRenderInline && WebView) {
    return (
      <View ref={placeRef} collapsable={false}>
        {canMount && preview.status === "ready" ? (
          <View style={s.webWrap} {...imageLabelProps(t("rich.chemistry_2d_a11y", { name: name?.trim() || smiles }))}>
            <WebView
              key={preview.webViewKey}
              {...preview.webViewProps}
              scrollEnabled={false}
              style={s.webview}
              javaScriptEnabled
              domStorageEnabled={false}
              onLoadEnd={onLoaded}
            />
          </View>
        ) : (
          <View style={s.loadingWrap}>
            <ActivityIndicator color={theme.primary} />
          </View>
        )}
      </View>
    );
  }
  return (
    <View style={s.previewBox}>
      <Text style={s.previewText}>{smiles}</Text>
      <Text style={s.fallbackHint}>{t("rich.chemistry_dev_build")}</Text>
    </View>
  );
}

export function ChemistryBlock({ content }: Props) {
  const { t } = useTranslation();

  const parsed = useMemo(() => parseChemistryFence(content), [content]);
  const smiles = parsed?.smiles ?? "";
  const caption = parsed?.caption;
  useFenceRefused("chemistry", content, parsed === null);

  if (!parsed) {
    return (
      <VisualCard label={t("rich.chemistry_structure")} icon="flask">
        <MoleculeNote text={t("rich.chemistry_invalid")} />
      </VisualCard>
    );
  }

  return (
    <VisualCard
      label={t("rich.chemistry_structure")}
      icon="flask"
      actions={<CopyButton text={smiles} accessibilityLabel={t("rich.chemistry_copy_smiles")} />}
    >
      {caption ? <MoleculeCaption text={caption} /> : null}

      <Chemistry2DView smiles={smiles} fence="chemistry" name={caption} />
    </VisualCard>
  );
}

function makeStyles(t: Theme) {
  return StyleSheet.create({
    webWrap: { height: PREVIEW_HEIGHT, backgroundColor: t.bg },
    webview: { flex: 1, backgroundColor: "transparent" },
    loadingWrap: {
      height: PREVIEW_HEIGHT,
      backgroundColor: t.bg,
      alignItems: "center",
      justifyContent: "center",
    },
    previewBox: {
      paddingHorizontal: Space.sm + 2,
      paddingVertical: Space.xs + 2,
      backgroundColor: t.contentSurface,
      borderBottomWidth: StyleSheet.hairlineWidth,
      borderBottomColor: t.border,
    },
    previewText: { ...Type.meta, ...CODE_FACE, lineHeight: 18, color: t.textSecondary },
    fallbackHint: { ...Type.meta, color: t.textTertiary, marginTop: Space.xs },
  });
}
