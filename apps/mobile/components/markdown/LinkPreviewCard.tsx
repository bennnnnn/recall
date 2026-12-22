import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { Icon } from "@/ui/icons/Icon";
import { useTranslation } from "react-i18next";

import { useLinkPreviewAllowed } from "@/components/markdown/LinkPreviewTrust";
import { useRichBlockPlace } from "@/components/rich/useRichBlockPlace";
import { busyPreviewRetryAt, fetchLinkPreview, linkPreviewAsked, LinkPreview } from "@/lib/links/preview";
import { openAllowedUrl } from "@/lib/links/schemePolicy";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { IconSize } from "@/ui/icons/sizes";
import { PARAGRAPH_GAP } from "@/components/markdown/markdownContentStyles";

type Props = { url: string };

/**
 * Times a card on screen asks again after a busy refusal. This phone asks for three previews
 * at a time, as many as the server loads at once (`lib/links/preview.ts`), so a refusal means
 * another install of the account holds slots; its previews end within the server's 8 s
 * deadline. Bounded, since every request counts against the server's 20 a minute.
 */
const BUSY_RETRIES = 2;
/**
 * A link not asked for yet is asked once its card has been on screen this long: a card scrolled
 * past joined the shared queue and was fetched later all the same (perf audit 2026-12-20), and
 * a row the list keeps drawn off screen asks nothing (review of #3166).
 */
export const PREVIEW_SETTLE_MS = 300;

/**
 * A link's card. Its state belongs to its link: a list row recycled for another link starts a
 * new card, never showing the last link's title over the new one's address (review of #3166).
 */
export function LinkPreviewCard({ url }: Props) {
  const theme = useTheme();
  const { t } = useTranslation();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const mayFetch = useLinkPreviewAllowed(url);
  const card = { s, theme, t, url, open: () => { void openAllowedUrl(url); } };
  // Untrusted links never fetch, measure or subscribe to viewport changes.
  if (!mayFetch) return cardBody({ ...card, preview: null, plain: true });
  return <LinkCard key={url} {...card} />;
}

type CardProps = {
  s: ReturnType<typeof makeStyles>;
  theme: Theme;
  t: (key: string) => string;
  url: string;
  open: () => void;
};

/** How a card's last ask failed: a busy refusal is asked again when the card is next on screen. */
type Failure = "none" | "busy" | "final";

function LinkCard(props: CardProps) {
  const { url, s } = props;
  const [preview, setPreview] = useState<LinkPreview | null>(null);
  const [failure, setFailure] = useState<Failure>("none");
  // Settled (its preview, or a failure never asked again): where it is no longer matters, so
  // a scrolling thread neither measures it nor asks for it again (review of #3166).
  const settled = preview !== null || failure === "final";
  const { ref: placeRef, onScreen } = useRichBlockPlace(!settled);

  useEffect(() => {
    if (settled) return;
    // A cached or in-flight answer can populate an offscreen row before it scrolls into view.
    const asked = linkPreviewAsked(url);
    if (!asked && !onScreen) return;
    let cancelled = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    // Counted each time the card comes on screen: a list row recycled for another link starts
    // its own count.
    let retriesLeft = BUSY_RETRIES;
    // Cards showing the same link wait for the same moment and then share one request.
    const askAt = (at: number) => {
      retry = setTimeout(() => (Date.now() < at ? askAt(at) : load()), Math.max(0, at - Date.now()));
    };
    const load = () => {
      fetchLinkPreview(url).then(
        (data) => {
          if (cancelled) return;
          setPreview(data);
          setFailure("none");
        },
        () => {
          if (cancelled) return;
          // Only a busy refusal is asked again while the card is shown; any other failure never is.
          const at = busyPreviewRetryAt(url);
          setFailure(at === null ? "final" : "busy");
          if (!onScreen || at === null || retriesLeft === 0) return;
          retriesLeft -= 1;
          askAt(at);
        },
      );
    };
    if (asked) load();
    else retry = setTimeout(load, PREVIEW_SETTLE_MS);
    return () => {
      cancelled = true;
      clearTimeout(retry);
    };
  }, [url, onScreen, settled]);

  // Measured where it is on the chat's screen (`useRichBlockPlace`); no list around it, it is.
  return (
    <View ref={placeRef} collapsable={false} style={s.place}>
      {cardBody({ ...props, preview, plain: failure !== "none" })}
    </View>
  );
}

function cardBody({ s, theme, t, url, open, preview, plain }: CardProps & {
  preview: LinkPreview | null; plain: boolean;
}): ReactNode {
  if (plain) {
    return (
      <Pressable
        style={s.wrap}
        onPress={open}
        accessibilityRole="link"
        accessibilityLabel={url}
      >
        <Icon name="link" size={IconSize.xs} color={theme.link} />
        <Text style={s.url} numberOfLines={2}>
          {url}
        </Text>
      </Pressable>
    );
  }

  if (!preview) {
    return (
      <View style={[s.wrap, s.loading]}>
        <Text style={s.loadingText}>{t("chat.link_preview_loading")}</Text>
      </View>
    );
  }

  return (
    <Pressable
      style={s.wrap}
      onPress={open}
      accessibilityRole="link"
      accessibilityLabel={preview.title || preview.url}
    >
      <Text style={s.title} numberOfLines={2}>
        {preview.title || preview.url}
      </Text>
      {preview.description ? (
        <Text style={s.desc} numberOfLines={3}>
          {preview.description}
        </Text>
      ) : null}
      <Text style={s.domain}>{preview.domain}</Text>
    </Pressable>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    wrap: {
      alignSelf: "stretch",
      borderRadius: Radius.card,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: theme.border,
      backgroundColor: theme.surface,
      paddingHorizontal: Space.sm,
      paddingVertical: Space.sm,
      marginTop: 0,
      marginBottom: PARAGRAPH_GAP,
      gap: Space.xxs,
    },
    place: { alignSelf: "stretch" },
    loading: { opacity: 0.7 },
    loadingText: { ...Type.secondary, color: theme.textSecondary },
    title: { ...Type.callout, ...Weight.bold, color: theme.text },
    desc: { ...Type.secondary, lineHeight: 20, color: theme.textSecondary },
    domain: { ...Type.meta, color: theme.link, marginTop: 2 },
    url: { flex: 1, ...Type.secondary, color: theme.link },
  });
}
