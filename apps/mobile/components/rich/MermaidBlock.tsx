/**
 * Mermaid diagram — inline SVG render via WebView (dev build), with source fallback.
 */
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";
import { Icon } from "@/ui/icons/Icon";

import { CopyButton } from "@/components/CopyButton";
import { MermaidFullScreen } from "@/components/rich/MermaidFullScreen";
import { PreviewLostNote } from "@/components/rich/PreviewLostNote";
import { usePreviewPage } from "@/components/rich/usePreviewPage";
import { useWebPreviewHeight } from "@/components/rich/useWebPreviewHeight";
import { imageLabelProps } from "@/components/rich/imageLabel";
import { VisualCard } from "@/components/rich/VisualCard";
import { useInlineWebView } from "@/components/rich/useInlineWebView";
import { CODE_FACE } from "@/lib/theme/fonts";
import { mermaidSpokenParts, mermaidTitleKey } from "@/lib/mermaid/kind";
import { MERMAID_PREVIEW_HEIGHT } from "@/lib/mermaid/previewHeight";
import { MERMAID_PAGE, mermaidPreviewConfig } from "@/lib/mermaid/previewHtml";
import { mermaidDisplaySource } from "@/lib/mermaid/displayLabels";
import { sanitizeMermaidNodeLabels } from "@/lib/mermaid/sanitize";
import { Theme, useTheme } from "@/lib/theme/colors";
import { getPreviewWebView } from "@/lib/webView";
import { IconSize } from "@/ui/icons/sizes";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";

type Props = { content: string };

export function MermaidBlock({ content }: Props) {
  const theme = useTheme();
  const { t } = useTranslation();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const [showSource, setShowSource] = useState(false);
  const [fullScreen, setFullScreen] = useState(false);
  const { expanded, height, frameHeight, clipped, wide, renderError, onMessage, toggleExpanded } =
    useWebPreviewHeight({
      rules: MERMAID_PREVIEW_HEIGHT,
      page: "mermaid",
      errorText: t("rich.diagram_error"),
    });

  const { sanitized, drawn } = useMermaidSources(content);
  const config = useMemo(() => mermaidPreviewConfig(drawn, theme), [drawn, theme]);
  const previewWebView = getPreviewWebView();
  const WebView = previewWebView?.Component;
  const canRenderInline = previewWebView?.mode === "rnc";
  const preview = usePreviewPage(MERMAID_PAGE, config, {
    active: Boolean(WebView) && canRenderInline,
    onMessage,
  });
  const { canMount, onLoaded, placeRef } = useInlineWebView( // the error and source views hold no slot
    Boolean(WebView) && canRenderInline && preview.status === "ready" && !renderError && !showSource,
  );
  const previewError = preview.status === "failed" ? t("rich.diagram_error") : null;
  const { title, spoken } = useMermaidTitles(drawn);

  return (
    <VisualCard
      label={title}
      icon="network"
      headerRight={
        <Pressable
          onPress={() => setShowSource((v) => !v)}
          hitSlop={12}
          accessibilityRole="button"
          accessibilityLabel={showSource ? t("rich.diagram") : t("rich.source")}
        >
          <Icon
            name={showSource ? "eye-off" : "code"}
            size={IconSize.sm}
            color={theme.primary}
          />
        </Pressable>
      }
      actions={
        <MermaidActions
          source={sanitized}
          sizeToggle={clipped || expanded ? { expanded, toggle: toggleExpanded } : null}
          onFullScreen={canRenderInline && WebView ? () => setFullScreen(true) : null}
          theme={theme}
          styles={s}
        />
      }
    >
      <MermaidFullScreen
        visible={fullScreen}
        source={drawn}
        title={title}
        onClose={() => setFullScreen(false)}
      />
      {renderError || previewError ? (
        <View style={s.previewBox}>
          <Icon name="alert-circle" size={IconSize.sm} color={theme.danger} />
          <Text style={[s.previewText, { color: theme.danger }]}>{renderError ?? previewError}</Text>
        </View>
      ) : showSource ? (
        <View style={s.previewBox}>
          <Text style={s.previewText}>{sanitized}</Text>
        </View>
      ) : preview.status === "lost" ? <PreviewLostNote onRetry={preview.retry} /> : canRenderInline && WebView ? (
        <View ref={placeRef} collapsable={false}>{canMount && preview.status === "ready" ? (
          <View style={[s.webWrap, { height }]} {...imageLabelProps(spoken)}>
            <WebView
              key={preview.webViewKey}
              {...preview.webViewProps}
              {...scrollProps(wide, clipped)}
              bounces={false}
              overScrollMode="never"
              style={[s.webview, { height: frameHeight }]}
              javaScriptEnabled
              domStorageEnabled={false}
              onLoadEnd={onLoaded}
            />
          </View>
        ) : (
          <View testID="mermaid-loading" style={[s.loadingWrap, { height }]}>
            <ActivityIndicator color={theme.primary} />
          </View>
        )}</View>
      ) : (
        <View style={s.previewBox}>
          <Text style={s.previewText} numberOfLines={6}>
            {sanitized}
          </Text>
          <Text style={s.fallbackHint}>{t("rich.mermaid_dev_build")}</Text>
        </View>
      )}
    </VisualCard>
  );
}

/**
 * A wider diagram, kept readable, scrolls sideways; none scrolls down. The WebView is the
 * page's whole height and the card clips a taller one (expand or full screen shows the
 * rest), so a vertical swipe always moves the chat: a tall diagram that scrolled inside
 * the card held every swipe, and the chat could not move past it.
 */
function scrollProps(wide: boolean, clipped: boolean) {
  return {
    scrollEnabled: wide,
    // With nested scroll, Android's WebView held every swipe.
    nestedScrollEnabled: false,
    showsVerticalScrollIndicator: false,
    // Drawn at the WebView's own bottom, which a clipped card hides.
    showsHorizontalScrollIndicator: wide && !clipped,
  };
}

/** The diagram as written (source view, Copy), and as the card draws it (`displayLabels`). */
function useMermaidSources(content: string): { sanitized: string; drawn: string } {
  const sanitized = useMemo(() => sanitizeMermaidNodeLabels(content.trim()), [content]);
  const drawn = useMemo(() => mermaidDisplaySource(sanitized), [sanitized]);
  return { sanitized, drawn };
}

/** The card's title, and what a screen reader hears of the drawing (GFX-02): the title and the texts it names. */
function useMermaidTitles(source: string): { title: string; spoken: string } {
  const { t } = useTranslation();
  const title = t(mermaidTitleKey(source));
  const parts = useMemo(() => mermaidSpokenParts(source), [source]);
  return { title, spoken: parts ? t("rich.mermaid_a11y", { kind: title, parts }) : title };
}

/** Copy, the card's height toggle and full screen. */
function MermaidActions({
  source,
  sizeToggle,
  onFullScreen,
  theme,
  styles: s,
}: {
  source: string;
  sizeToggle: { expanded: boolean; toggle: () => void } | null;
  onFullScreen: (() => void) | null;
  theme: Theme;
  styles: ReturnType<typeof makeStyles>;
}) {
  const { t } = useTranslation();

  return (
    <>
      <CopyButton text={source} />
      {sizeToggle ? (
        <Pressable
          style={s.iconBtn}
          onPress={sizeToggle.toggle}
          hitSlop={8}
          accessibilityRole="button"
          accessibilityLabel={sizeToggle.expanded ? t("rich.collapse") : t("rich.expand")}
        >
          <Icon
            name={sizeToggle.expanded ? "collapse" : "expand"}
            size={IconSize.sm}
            color={theme.textSecondary}
          />
        </Pressable>
      ) : null}
      {onFullScreen ? (
        <Pressable
          style={s.iconBtn}
          onPress={onFullScreen}
          hitSlop={8}
          accessibilityRole="button"
          accessibilityLabel={t("rich.diagram_full_screen")}
        >
          <Icon name="scan" size={IconSize.sm} color={theme.textSecondary} />
        </Pressable>
      ) : null}
    </>
  );
}

function makeStyles(t: Theme) {
  return StyleSheet.create({
    // Clips the WebView, which is the diagram's whole height, to the card's.
    webWrap: { backgroundColor: t.bg, overflow: "hidden" },
    webview: { backgroundColor: "transparent" },
    // Its height is the diagram's (`height`), so a WebView let go leaves no jump.
    loadingWrap: {
      backgroundColor: t.bg,
      alignItems: "center",
      justifyContent: "center",
    },
    previewBox: {
      paddingHorizontal: Space.sm,
      paddingVertical: Space.sm,
      backgroundColor: t.contentSurface,
      borderBottomWidth: StyleSheet.hairlineWidth,
      borderBottomColor: t.border,
    },
    previewText: { ...Type.meta, ...CODE_FACE, lineHeight: 18, color: t.textSecondary },
    fallbackHint: { ...Type.meta, color: t.textTertiary, marginTop: Space.xs },
    iconBtn: {
      width: 32,
      height: 32,
      alignItems: "center",
      justifyContent: "center",
    },
  });
}
