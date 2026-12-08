import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { Confetti, CONFETTI_MS } from "@/features/billing/components/Confetti";
import { useAuthOptional } from "@/contexts/AuthContext";
import { dismissProWelcome, proWelcomeDue, subscribeProWelcome } from "@/features/billing/model/proWelcome";
import { planNameKey } from "@/lib/plan";
import { Theme, useTheme, withAlpha } from "@/lib/theme/colors";
import { useReduceMotionSetting } from "@/lib/theme/reduceMotion";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Type, Weight } from "@/lib/theme/type";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";
import { FullScreenModal } from "@/ui/overlay/FullScreenModal";

/**
 * The plans page slides away first: an iOS modal opened while another is still closing is
 * never shown. Past this the page has gone.
 */
export const AFTER_PLANS_CLOSE_MS = 600;

/** How long the thanks stays: about as long as the confetti falls. A tap closes it sooner. */
export const PRO_WELCOME_MS = CONFETTI_MS + 400;

/**
 * Mounted once in the root layout: "Thanks for going Pro!" with confetti, once the plans page
 * that turned Pro on has closed (`proWelcome.ts` says when it is due), only for the account it
 * was due for. It closes by itself; a tap anywhere closes it sooner. No confetti with Reduce
 * Motion on.
 */
export function ProWelcome() {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const account = useAuthOptional()?.user?.id ?? null;
  const due = useSyncExternalStore(subscribeProWelcome, proWelcomeDue);
  const reduceMotion = useReduceMotionSetting();
  const [open, setOpen] = useState(false);
  const close = useCallback(() => {
    setOpen(false);
    dismissProWelcome();
  }, []);

  const dueHere = due != null && due.account === account;
  useEffect(() => {
    if (!dueHere) return;
    const timer = setTimeout(() => setOpen(true), AFTER_PLANS_CLOSE_MS);
    return () => clearTimeout(timer);
  }, [dueHere]);
  useEffect(() => {
    if (!open) return;
    const timer = setTimeout(close, PRO_WELCOME_MS);
    return () => clearTimeout(timer);
  }, [open, close]);

  const title = t("upgrade.welcome_title", { plan: t(planNameKey("pro")) });
  return (
    <FullScreenModal visible={open} transparent animationType="fade" statusBarTranslucent onRequestClose={close}>
      <Pressable style={s.backdrop} onPress={close} accessibilityRole="button" accessibilityLabel={title} testID="pro-welcome">
        {reduceMotion === false ? <Confetti /> : null}
        <View style={s.card}>
          <Icon name="sparkles" size={IconSize.lg} color={theme.primary} />
          <Text style={s.title} accessibilityRole="header">
            {title}
          </Text>
        </View>
      </Pressable>
    </FullScreenModal>
  );
}

const makeStyles = (theme: Theme) =>
  StyleSheet.create({
    backdrop: {
      flex: 1,
      alignItems: "center",
      justifyContent: "center",
      padding: Space.xl,
      backgroundColor: withAlpha(theme.text, theme.isDark ? 0.5 : 0.25),
    },
    card: {
      alignItems: "center",
      gap: Space.sm,
      paddingHorizontal: Space.xl,
      paddingVertical: Space.lg,
      borderRadius: Radius.xl,
      backgroundColor: theme.isDark ? theme.surface : theme.elevated,
    },
    title: { ...Type.title, ...Weight.bold, color: theme.text, textAlign: "center" },
  });
