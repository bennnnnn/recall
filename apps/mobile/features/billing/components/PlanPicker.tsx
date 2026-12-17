/**
 * The plans page's expandable benefits,
 * what is paid today and next, and the links a store asks of a subscription page.
 */
import { useMemo, useState } from "react";
import { Image } from "expo-image";
import { useTranslation } from "react-i18next";
import { Platform, Pressable, StyleSheet, Text, View } from "react-native";

import { PLAN_BENEFITS, type PlanBenefit } from "@/features/billing/model/planBenefits";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";
import type { TimelineRow } from "@/features/billing/model/planCopy";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { getLegalPrivacyUrl, getLegalTermsUrl } from "@/lib/legalUrls";
import { openAllowedUrl } from "@/lib/links/schemePolicy";
import { Theme, useTheme, withAlpha } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";

/** The page's text grows with the phone's text size up to this, so it still fits one screen. */
export const PLANS_FONT_SCALE = 1.3;

/** A compact list that expands in place, keeping the pricing section in reading order. */
export function PlanBenefits({ more, less }: { more: string; less: string }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const [expanded, setExpanded] = useState(false);

  function row(feature: PlanBenefit) {
    const ink = feature.accent[theme.scheme].primary;
    return (
      <View key={feature.label} style={s.cardItem}>
        {Platform.OS === "ios" ? (
          <Image source={feature.symbol} style={s.symbol} tintColor={ink} contentFit="contain" accessible={false} />
        ) : (
          <Icon name={feature.icon} size={IconSize.sm} color={ink} />
        )}
        <Text style={s.cardBody}>{t(feature.label)}</Text>
      </View>
    );
  }

  return (
    <View style={s.cardList} testID="upgrade-benefits">
      {(expanded ? PLAN_BENEFITS : PLAN_BENEFITS.slice(0, 5)).map(row)}
      <Disclosure open={expanded} label={expanded ? less : more} onPress={() => setExpanded(!expanded)} />
    </View>
  );
}

function Disclosure({ open, label, onPress }: { open: boolean; label: string; onPress: () => void }) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  return (
    <Pressable onPress={onPress} style={s.more} accessibilityRole="button" accessibilityState={{ expanded: open }}>
      <Text style={s.moreText}>{label}</Text>
      <Icon name={open ? "chevron-up" : "chevron-down"} size={IconSize.xs} color={theme.primary} />
    </Pressable>
  );
}

export function PlanTimeline({ rows }: { rows: readonly TimelineRow[] }) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  return (
    <View style={s.timelineRows}>
      {rows.map((row) => (
        <View key={row.label} style={s.timelineRow}>
          <Text style={s.timelineLabel}>{row.label}</Text>
          {row.chip ? (
            <View style={s.trialChip}>
              <Text style={s.trialChipText}>{row.chip}</Text>
            </View>
          ) : null}
          <Text style={s.amount}>{row.amount}</Text>
        </View>
      ))}
    </View>
  );
}

/** A small link is about 17pt tall: this makes it a 45pt target. */
const SMALL_LINK_SLOP = { top: 14, bottom: 14, left: Space.xs, right: Space.xs };

/** Privacy, Terms and (when the build can sell) Restore: what a store asks of a subscription
 * page. The renewal terms precede these links. */
export function PlansSmallPrint({
  links,
  restore,
}: {
  links: { terms: string; privacy: string };
  restore?: { label: string; onPress: () => void; disabled: boolean };
}) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const items = [
    { label: links.privacy, onPress: () => void openAllowedUrl(getLegalPrivacyUrl()), disabled: false, role: "link" as const },
    { label: links.terms, onPress: () => void openAllowedUrl(getLegalTermsUrl()), disabled: false, role: "link" as const },
    ...(restore ? [{ ...restore, role: "button" as const }] : []),
  ];
  return (
    <View style={s.small}>
      <View style={s.smallLinks}>
        {items.map((item, index) => (
          <View key={item.label} style={s.smallLinkRow}>
            {index > 0 ? (
              <Text style={s.smallDivider} accessibilityElementsHidden importantForAccessibility="no">
                |
              </Text>
            ) : null}
            <Pressable
              onPress={item.onPress}
              disabled={item.disabled}
              accessibilityRole={item.role}
              accessibilityLabel={item.label}
              hitSlop={SMALL_LINK_SLOP}
            >
              <Text style={s.smallLink}>{item.label}</Text>
            </Pressable>
          </View>
        ))}
      </View>
    </View>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    cardList: { gap: Space.xs },
    symbol: { width: IconSize.sm, height: IconSize.sm, fontSize: IconSize.sm },
    cardItem: { flexDirection: "row", alignItems: "center", gap: Space.sm },
    cardBody: { flex: 1, ...Type.body, color: theme.text },
    more: { flexDirection: "row", alignItems: "center", gap: Space.xxs, alignSelf: "flex-start", minHeight: Space.minTouch },
    moreText: { ...Type.secondary, ...Weight.semibold, color: theme.primary, flexShrink: 1 },
    timelineRows: { gap: Space.xs },
    timelineRow: { flexDirection: "row", alignItems: "center", gap: Space.xs },
    timelineLabel: { flex: 1, ...Type.secondary, color: theme.textSecondary },
    trialChip: {
      borderRadius: Radius.full,
      backgroundColor: withAlpha(theme.primary, theme.isDark ? 0.24 : 0.12),
      paddingHorizontal: Space.xxs,
      paddingVertical: 1,
      flexShrink: 1,
    },
    trialChipText: { ...Type.micro, ...Weight.semibold, color: theme.primary },
    amount: { ...Type.body, ...Weight.semibold, color: theme.text, fontVariant: ["tabular-nums"] },
    small: { gap: Space.sm, alignItems: "center" },
    smallLinks: { flexDirection: "row", flexWrap: "wrap", justifyContent: "center" },
    smallLinkRow: { flexDirection: "row", alignItems: "center", gap: Space.md, marginHorizontal: Space.sm },
    smallDivider: { ...Type.caption, color: theme.textTertiary },
    smallLink: { ...Type.caption, ...Weight.semibold, color: theme.textSecondary },
  });
}
