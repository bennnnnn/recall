import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { useAuthOptional } from "@/contexts/AuthContext";
import { dismissProWelcome, type ProWelcome, proWelcomeDue, subscribeProWelcome } from "@/features/billing/model/proWelcome";
import { formatDate } from "@/lib/datetime/format";
import type { Translate } from "@/lib/i18n/translate";
import { planNameKey } from "@/lib/plan";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { Type, Weight } from "@/lib/theme/type";
import { Button } from "@/ui/controls/Button";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";
import { Sheet } from "@/ui/overlay/Sheet";

/**
 * The plans page slides away first: an iOS modal opened while another is still closing is
 * never shown. Past this the page has gone.
 */
export const AFTER_PLANS_CLOSE_MS = 600;

/**
 * What Pro adds, in the plans page's own words (`planCopy.PRO_ADDS`, held to the server's
 * allowances): four of them, with no counts (owner, 2026-11-24).
 */
const UNLOCKED = ["upgrade.benefit_chat", "chat.live_talk_a11y", "upgrade.benefit_more_images", "upgrade.benefit_searches"] as const;

/** The line under the title: thanks, or that the free trial is on and when it renews. */
function welcomeLine(welcome: Pick<ProWelcome, "trial" | "renews">, t: Translate): string {
  if (!welcome.trial) return t("upgrade.welcome_line");
  if (!welcome.renews) return t("upgrade.welcome_trial");
  return t("upgrade.welcome_trial_renews", {
    plan: t(planNameKey("pro")),
    date: formatDate(welcome.renews, "monthDayYear"),
  });
}

/**
 * Mounted once in the root layout: the welcome to Pro, once the plans page that turned it on
 * has closed (`proWelcome.ts` says when it is due). Only for the account it was due for.
 */
export function ProWelcomeSheet() {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const account = useAuthOptional()?.user?.id ?? null;
  const due = useSyncExternalStore(subscribeProWelcome, proWelcomeDue);
  // The last welcome shown stays as the sheet slides away: only `open` closes it.
  const [shown, setShown] = useState<ProWelcome | null>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!due) return;
    const timer = setTimeout(() => {
      setShown(due);
      setOpen(true);
    }, AFTER_PLANS_CLOSE_MS);
    return () => clearTimeout(timer);
  }, [due]);

  const close = () => {
    setOpen(false);
    dismissProWelcome();
  };
  const welcome = shown && shown.account === account ? shown : null;
  const plan = t(planNameKey("pro"));

  return (
    <Sheet visible={open && welcome != null} onClose={close} contentContainerStyle={s.sheet}>
      <View style={s.body} testID="pro-welcome">
        <Text style={s.title} accessibilityRole="header">
          {t("upgrade.welcome_title", { plan })}
        </Text>
        {welcome ? <Text style={s.line}>{welcomeLine(welcome, t)}</Text> : null}
        <View style={s.list} testID="pro-welcome-unlocked">
          {UNLOCKED.map((key) => (
            <View key={key} style={s.item}>
              <Icon name="check" size={IconSize.sm} color={theme.primary} />
              <Text style={s.itemText}>{t(key)}</Text>
            </View>
          ))}
        </View>
        <Button title={t("onboarding.get_started")} onPress={close} size="lg" testID="pro-welcome-start" />
      </View>
    </Sheet>
  );
}

const makeStyles = (theme: Theme) =>
  StyleSheet.create({
    sheet: { paddingHorizontal: Space.lg },
    body: { gap: Space.md, paddingTop: Space.xs },
    title: { ...Type.display, color: theme.text, textAlign: "center" },
    line: { ...Type.body, color: theme.textSecondary, textAlign: "center" },
    list: { gap: Space.sm, paddingVertical: Space.xs },
    item: { flexDirection: "row", alignItems: "center", gap: Space.sm },
    itemText: { ...Type.body, ...Weight.medium, color: theme.text, flexShrink: 1 },
  });
