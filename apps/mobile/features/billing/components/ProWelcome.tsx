import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { AccessibilityInfo, AppState, Pressable, StyleSheet, Text, View } from "react-native";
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

function inFront(state: string | null | undefined): boolean {
  return state !== "inactive" && state !== "background";
}

/** Whether the app is in front: an OS alert over it (the trial reminder's notification
 * permission, asked as the trial starts) makes it inactive. */
function useAppActive(): boolean {
  // "unknown" before the first report counts as in front.
  const [active, setActive] = useState(inFront(AppState.currentState));
  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) => setActive(inFront(state)));
    return () => sub.remove();
  }, []);
  return active;
}

/** Whether a screen reader is on: the thanks then waits for a tap, never closing mid-sentence. */
function useScreenReader(): boolean {
  const [on, setOn] = useState(false);
  useEffect(() => {
    let live = true;
    void AccessibilityInfo.isScreenReaderEnabled().then((enabled) => {
      if (live) setOn(enabled);
    });
    const sub = AccessibilityInfo.addEventListener("screenReaderChanged", setOn);
    return () => {
      live = false;
      sub.remove();
    };
  }, []);
  return on;
}

/**
 * Mounted once in the root layout: "Thanks for going Pro!" with confetti, once the plans page
 * that turned Pro on has closed (`proWelcome.ts` says when it is due), only for the account it
 * was due for. It closes by itself while the app is in front (an OS alert over it, the trial
 * reminder's permission, pauses it), never with a screen reader on; a tap anywhere closes it.
 * No confetti with Reduce Motion on.
 */
export function ProWelcome() {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const account = useAuthOptional()?.user?.id ?? null;
  const due = useSyncExternalStore(subscribeProWelcome, proWelcomeDue);
  const reduceMotion = useReduceMotionSetting();
  const active = useAppActive();
  const screenReader = useScreenReader();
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
  // Paused behind an OS alert: the full time again once the app is back in front.
  const timed = open && active && !screenReader;
  useEffect(() => {
    if (!timed) return;
    const timer = setTimeout(close, PRO_WELCOME_MS);
    return () => clearTimeout(timer);
  }, [timed, close]);

  const title = t("upgrade.welcome_title", { plan: t(planNameKey("pro")) });
  return (
    // Only for its account: a sign-out while it shows takes it away.
    <FullScreenModal visible={open && dueHere} transparent animationType="fade" statusBarTranslucent onRequestClose={close}>
      <Pressable
        style={s.backdrop}
        onPress={close}
        accessibilityRole="button"
        accessibilityLabel={title}
        accessibilityHint={t("common.close")}
        testID="pro-welcome"
      >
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
