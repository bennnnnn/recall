import { type ReactNode, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { LinearGradient } from "expo-linear-gradient";
import { useWindowInsets } from "@/ui/hooks/useWindowInsets";
import { useTranslation } from "react-i18next";

import {
  PlanBenefits,
  PLANS_FONT_SCALE,
  PlansSmallPrint,
  PlanTimeline,
} from "@/features/billing/components/PlanPicker";
import {
  perWeekLine,
  startTrialText,
  timelineRows,
  trialPriceLine,
  yearlySaving,
} from "@/features/billing/model/planCopy";
import { PLANS_PROFILE_STALE_MS, useRereadProfile } from "@/contexts/profileReread";
import { FullScreenModal } from "@/ui/overlay/FullScreenModal";
import { useLiveAnnouncement } from "@/ui/hooks/useLiveAnnouncement";
import { Button } from "@/ui/controls/Button";
import { IconButton } from "@/ui/controls/IconButton";
import { SegmentedControl } from "@/ui/controls/SegmentedControl";
import { useCanRemindTrialEnd, usePlanPurchase } from "@/features/billing/hooks/usePlanPurchase";
import { useStoreOffer } from "@/features/billing/hooks/useStoreOffer";
import { useSubscriptionActions } from "@/features/billing/hooks/useSubscriptionActions";
import { BILLING_PERIODS, type BillingPeriod, type PlanPackage } from "@/features/billing/model/purchases";
import { heldPurchase, subscribeHeldPurchase } from "@/features/billing/model/heldPurchase";
import { DEV_PREVIEW_OFFER } from "@/features/billing/model/devPreviewOffer";
import { deviceLocaleTag } from "@/lib/i18n/deviceLanguage";
import { trialAllowsReminder } from "@/features/billing/model/trialReminder";
import { BrandAccent } from "@/lib/theme/accentRuntime";
import { type PaidPlanId, planNameKey, planOf, upgradeTargets } from "@/lib/plan";
import { Radius } from "@/lib/theme/radius";
import { READING_COLUMN, Space } from "@/lib/theme/space";
import { trackProductEvent } from "@/lib/productAnalytics";
import { Theme, useTheme, withAlpha } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import type { Translate } from "@/lib/i18n/translate";

/** Where the sheet was opened from: "welcome" is the offer after the first sign-in, "nudge"
 * the one now and then after it (`welcomePlans`). */
export type UpgradeSource =
  | "quota"
  | "model_gate"
  | "settings"
  | "voice"
  | "live_talk"
  | "welcome"
  | "nudge"
  | "drawer"
  | "other";

type Props = {
  visible: boolean;
  onClose: () => void;
  source?: UpgradeSource;
};

/** The plans page: the one paid plan, monthly or yearly, on a full screen in Recall's indigo
 * whatever accent the phone has picked. Kept mounted; `visible` opens it. */
export function UpgradeSheet(props: Props) {
  return (
    <BrandAccent>
      <PlansPage {...props} />
    </BrandAccent>
  );
}

function PlansPage({ visible, onClose, source = "other" }: Props) {
  const { t, i18n } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const insets = useWindowInsets();
  const { token, user, syncSubscription, devUpgrade, setUpStore } = useSubscriptionActions();
  const current = planOf(user);
  // The one paid plan, or none for an account already on it.
  const plan = upgradeTargets(current)[0] ?? null;
  const { offer, loadingOffer, purchasesReady, retry } = useStoreOffer(visible, setUpStore);
  // A development build has no store: it shows example prices (`devPreviewOffer.ts`).
  const preview = __DEV__ && !purchasesReady;
  const packages = preview ? DEV_PREVIEW_OFFER.packages : offer.packages;
  // A purchase the store holds for approval: said so, and not offered a second time.
  const pending = useSyncExternalStore(subscribeHeldPurchase, heldPurchase);
  const canRemind = useCanRemindTrialEnd(visible);
  const { busy, error, setError, subscribe, restore } = usePlanPurchase({ token, user, pending, canRemind, syncSubscription, onClose, t });
  const { periods, period, setPicked } = usePeriodChoice(packages);
  usePaywallViewed(visible, source, setError);

  const pkg = packages[period];
  const trial = pkg?.trial;
  const shown = plan ?? (current === "free" ? null : current);
  const rows = timelineRows(pkg?.priceString, period, trial, new Date(), t);
  const saving = yearlySaving(packages);
  const perWeek = perWeekLine(pkg, deviceLocaleTag() ?? i18n?.language ?? "en", t);
  const note = (text: string) => (
    <Text style={s.note} maxFontSizeMultiplier={PLANS_FONT_SCALE}>
      {text}
    </Text>
  );

  return (
    <FullScreenModal visible={visible} animationType="slide" presentationStyle="fullScreen" statusBarTranslucent onRequestClose={onClose} testID="upgrade-page">
      <View style={[s.page, { paddingTop: insets.top, paddingBottom: insets.bottom }]}>
        <PlansWash theme={theme} style={s.wash} />
        <PlansTopBar
          restore={purchasesReady ? { onPress: () => void restore(), disabled: busy != null } : null}
          onClose={onClose}
          t={t}
          styles={s}
        />
        <ScrollView contentContainerStyle={s.content} showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled">
          {shown ? (
            <Text accessibilityRole="header" style={s.headline}>
              {t("upgrade.plan_title", { plan: t(planNameKey(shown)) })}
            </Text>
          ) : null}
          {current !== "free" ? note(t("upgrade.current_plan", { plan: t(planNameKey(current)) })) : null}
          {shown ? (
            <PlanBenefits
              more={t("upgrade.see_all_benefits", { plan: t(planNameKey(shown)) })}
              less={t("common.show_less")}
            />
          ) : null}
          {plan && (pkg || periods.length > 1) ? (
            <PlanBilling
              periodSwitch={periods.length > 1 ? (
                <PeriodSwitch periods={periods} period={period} saving={saving} onPick={busy == null ? setPicked : undefined} t={t} />
              ) : null}
              trialPrice={trialPriceLine(pkg, t)}
              perWeek={pkg ? perWeek : null}
              rows={pkg ? rows : null}
              styles={s}
            />
          ) : null}
          <PlansFooter
            plan={plan}
            pkg={pkg}
            purchasesReady={purchasesReady}
            loading={busy === "buy" || (loadingOffer && !pkg)}
            disabled={pending != null || (purchasesReady && !pkg) || busy === "restore"}
            pending={pending != null}
            error={error}
            reminder={trial && canRemind && trialAllowsReminder(trial) ? t("upgrade.trial_reminder") : null}
            legal={<PlansSmallPrint links={{ terms: t("terms.title"), privacy: t("privacy.title") }} />}
            onBuy={() => {
              if (pkg) void subscribe(pkg);
            }}
            onDevEnable={() => {
              if (plan) {
                void devUpgrade(plan).then((ok) => {
                  if (ok) onClose();
                });
              }
            }}
            t={t}
            styles={s}
          />
          {plan ? <StoreNotes unavailable={purchasesReady && offer.unavailable && !loadingOffer} purchasesReady={purchasesReady} onRetry={retry} t={t} styles={s} /> : null}
        </ScrollView>
      </View>
    </FullScreenModal>
  );
}

/** Restore at the top left (when the build can sell) and Close at the top right, on a faint
 * round well. A subscriber keeps Restore: a new phone finds the purchase there. */
function PlansTopBar({ restore, onClose, t, styles: s }: {
  restore: { onPress: () => void; disabled: boolean } | null;
  onClose: () => void;
  t: Translate;
  styles: ReturnType<typeof makeStyles>;
}) {
  const theme = useTheme();
  return (
    <View style={s.topBar}>
      {restore ? (
        <Pressable
          onPress={restore.onPress}
          disabled={restore.disabled}
          accessibilityRole="button"
          hitSlop={TOP_LINK_SLOP}
          style={({ pressed }) => (pressed ? s.pressed : null)}
          testID="upgrade-restore"
        >
          <Text style={s.restore} maxFontSizeMultiplier={PLANS_FONT_SCALE}>
            {t("upgrade.restore")}
          </Text>
        </Pressable>
      ) : (
        <View />
      )}
      <IconButton
        name="close"
        onPress={onClose}
        accessibilityLabel={t("common.close")}
        well={CLOSE_WELL}
        wellColor={withAlpha(theme.text, theme.isDark ? 0.14 : 0.06)}
        testID="upgrade-close"
      />
    </View>
  );
}

/** An indigo wash from the top of the page that fades into it. Every stop is the same indigo,
 * only less of it: a stop in the page's own colour would blend the two into a darker band. */
function PlansWash({ theme, style }: { theme: Theme; style: object }) {
  const ink = (alpha: number) => withAlpha(theme.primary, alpha);
  const strength = theme.isDark ? 1.6 : 1;
  return (
    <LinearGradient
      colors={[ink(0.2 * strength), ink(0.08 * strength), ink(0)]}
      locations={[0, 0.55, 1]}
      style={style}
      pointerEvents="none"
    />
  );
}

/** The close button's round well. */
const CLOSE_WELL = 34;
/** Restore is about 17pt tall: this makes it a 45pt target. */
const TOP_LINK_SLOP = { top: 14, bottom: 14, left: Space.xs, right: Space.xs };

/** The period switch, then what a trial then costs, the price a week and what its days bring. */
function PlanBilling({ periodSwitch, trialPrice, perWeek, rows, styles: s }: {
  periodSwitch: ReactNode;
  trialPrice: string | null;
  perWeek: string | null | undefined;
  rows: ReturnType<typeof timelineRows> | null;
  styles: ReturnType<typeof makeStyles>;
}) {
  return (
    <View style={s.billing}>
      {periodSwitch}
      {trialPrice ? (
        <Text style={s.trialPrice} maxFontSizeMultiplier={PLANS_FONT_SCALE} testID="upgrade-trial-price">
          {trialPrice}
        </Text>
      ) : null}
      {/* Under a trial line the week's price is its quiet aside: the billed price stays the
          largest (App Review 3.1.2, the owner's 2026-12-07 rule). */}
      {perWeek ? <Text style={trialPrice ? s.priceAside : s.price}>{perWeek}</Text> : null}
      {rows ? (
        <View style={s.details}>
          <PlanTimeline rows={rows} />
        </View>
      ) : null}
    </View>
  );
}

/** The periods the store sells (both before it has said, so the choice is seen); monthly to
 * start (the owner's choice, 2026-11-24). */
function usePeriodChoice(packages: Partial<Record<BillingPeriod, PlanPackage>>) {
  const sold = BILLING_PERIODS.filter((period) => packages[period]);
  const periods = sold.length > 0 ? sold : BILLING_PERIODS;
  const [picked, setPicked] = useState<BillingPeriod>("monthly");
  return { periods, period: periods.includes(picked) ? picked : periods[0], setPicked };
}

/** Counts each opening of the page once, clears the last opening's error, and reads the
 * account again: a refusal from a plan the phone's copy no longer matches (a Pro that lapsed)
 * opened a page with nothing to buy. */
function usePaywallViewed(visible: boolean, source: UpgradeSource, setError: (error: string | null) => void) {
  const rereadProfile = useRereadProfile();
  const wasVisible = useRef(false);
  useEffect(() => {
    if (visible && !wasVisible.current) {
      trackProductEvent("paywall_viewed", { source });
      setError(null);
      rereadProfile(PLANS_PROFILE_STALE_MS);
    }
    wasVisible.current = visible;
  }, [source, visible, setError, rereadProfile]);
}

/** Monthly | Yearly · Save 37%, on the page's tint. Still while a purchase runs. */
function PeriodSwitch({
  periods,
  period,
  saving,
  onPick,
  t,
}: {
  periods: readonly BillingPeriod[];
  period: BillingPeriod;
  saving: number | null;
  onPick: ((period: BillingPeriod) => void) | undefined;
  t: Translate;
}) {
  const theme = useTheme();
  return (
    <SegmentedControl
      segments={periods.map((key) => ({
        key,
        label: t(key === "yearly" ? "upgrade.period_yearly" : "upgrade.period_monthly"),
        suffix: key === "yearly" && saving ? { text: t("upgrade.period_yearly_save", { percent: saving }), color: theme.success } : undefined,
      }))}
      value={period}
      onChange={(next) => onPick?.(next)}
      accessibilityLabel={t("upgrade.billing_period")}
      // As large as the page's other text, so "Monthly" never breaks mid-word.
      maxFontSizeMultiplier={PLANS_FONT_SCALE}
      testID="upgrade-period"
    />
  );
}

/** What the store could not do: not answering (with Retry), or not in this build at all (a
 * development build then shows example prices, `devPreviewOffer.ts`). Never "Coming soon". */
function StoreNotes({
  unavailable,
  purchasesReady,
  onRetry,
  t,
  styles: s,
}: {
  unavailable: boolean;
  purchasesReady: boolean;
  onRetry: () => void;
  t: Translate;
  styles: ReturnType<typeof makeStyles>;
}) {
  return (
    <>
      {unavailable ? (
        <>
          <PlansError text={t("upgrade.store_unavailable")} style={s.error} />
          <Button title={t("common.retry")} onPress={onRetry} variant="secondary" />
        </>
      ) : null}
      {/* A release built without its store keys has no button: say why. A development build
          shows its example prices and its own switch instead. */}
      {purchasesReady || __DEV__ ? null : <Text style={s.note}>{t("upgrade.store_not_in_build")}</Text>}
    </>
  );
}

function PlansFooter({
  plan,
  pending,
  error,
  legal,
  reminder,
  styles: s,
  ...buy
}: {
  plan: PaidPlanId | null;
  pkg: PlanPackage | undefined;
  purchasesReady: boolean;
  loading: boolean;
  disabled: boolean;
  pending: boolean;
  error: string | null;
  reminder: string | null;
  legal: ReactNode;
  onBuy: () => void;
  onDevEnable: () => void;
  t: Translate;
  styles: ReturnType<typeof makeStyles>;
}) {
  const { t } = buy;
  return (
    <View style={s.footer}>
      {plan ? (
        <>
          <BuyButton plan={plan} {...buy} />
          {reminder ? <Text style={s.footerNote}>{reminder}</Text> : null}
          {buy.pkg ? (
            <Text style={s.footerNote}>
              {t(buy.pkg.period === "yearly" ? "upgrade.renews_yearly" : "upgrade.renews_monthly")}
            </Text>
          ) : null}
          {legal}
          {pending ? (
            <Text style={s.note} testID="upgrade-pending">
              {t("upgrade.purchase_pending")}
            </Text>
          ) : null}
        </>
      ) : (
        // A subscriber still has Privacy, Terms and Restore (a new phone finds the purchase there).
        legal
      )}
      {error ? <PlansError text={error} style={s.error} testID="upgrade-error" /> : null}
    </View>
  );
}

/** What went wrong, said to a screen reader as it appears (a purchase, the store). */
function PlansError({ text, style, testID }: { text: string; style: object; testID?: string }) {
  useLiveAnnouncement(text);
  return (
    <Text style={style} accessibilityRole="alert" accessibilityLiveRegion="assertive" testID={testID}>
      {text}
    </Text>
  );
}

/** Buys the plan for the picked period. A build with no store keys cannot sell: in
 * development it switches the plan without paying (the server's dev upgrade), and in a
 * release it says the store is missing (above). */
function BuyButton({
  plan,
  pkg,
  purchasesReady,
  loading,
  disabled,
  onBuy,
  onDevEnable,
  t,
}: {
  plan: PaidPlanId;
  /** The picked period's package, once the store has said it: its price, and its trial. */
  pkg: PlanPackage | undefined;
  purchasesReady: boolean;
  loading: boolean;
  disabled: boolean;
  onBuy: () => void;
  onDevEnable: () => void;
  t: Translate;
}) {
  const name = t(planNameKey(plan));
  if (!purchasesReady && !__DEV__) return null;
  return (
    <Button
      title={pkg?.trial ? startTrialText(pkg.trial, t) : t("upgrade.subscribe_plan", { plan: name })}
      onPress={purchasesReady ? onBuy : onDevEnable}
      loading={loading}
      disabled={disabled}
      size="lg"
      style={BUY_STYLE}
      testID={purchasesReady ? "upgrade-subscribe" : "upgrade-dev-enable"}
    />
  );
}

/** The buy button, a step taller than a large button: the page's one action. */
const BUY_STYLE = { minHeight: 58 };

const makeStyles = (theme: Theme) =>
  StyleSheet.create({
    page: { flex: 1, backgroundColor: theme.bg },
    wash: { position: "absolute", top: 0, left: 0, right: 0, height: "55%" },
    topBar: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", paddingHorizontal: Space.gutter, minHeight: Space.minTouch },
    restore: { ...Type.secondary, ...Weight.semibold, color: theme.textSecondary },
    pressed: { opacity: 0.6 },
    content: { width: "100%", maxWidth: READING_COLUMN, alignSelf: "center", paddingHorizontal: Space.gutter, paddingBottom: Space.md, gap: Space.md },
    headline: { ...Type.display, ...Weight.bold, color: theme.text },
    billing: { borderRadius: Radius.xl, backgroundColor: theme.surface, borderColor: theme.border, borderWidth: StyleSheet.hairlineWidth, padding: Space.md, gap: Space.xxs },
    details: { gap: Space.sm, borderTopWidth: StyleSheet.hairlineWidth, borderColor: theme.border, paddingTop: Space.sm },
    footer: { gap: Space.sm },
    footerNote: { ...Type.secondary, color: theme.textSecondary, textAlign: "center" },
    trialPrice: { ...Type.title, ...Weight.bold, color: theme.text, paddingTop: Space.sm },
    price: { ...Type.body, ...Weight.bold, color: theme.text, paddingTop: Space.sm },
    priceAside: { ...Type.secondary, color: theme.textSecondary, paddingBottom: Space.xs },
    error: { ...Type.secondary, color: theme.danger, textAlign: "center" },
    note: { ...Type.secondary, color: theme.textSecondary },
  });
