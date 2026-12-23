import { useEffect, useMemo, useState } from "react";
import { ActivityIndicator, AppState, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { Button } from "@/ui/controls/Button";
import { confirmDialog } from "@/ui/overlay/dialogs";
import { Space } from "@/lib/theme/space";
import { useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { onAppStateChange } from "@/lib/foregroundRefresh";
import type { ConnectivityStatus } from "@/lib/network/probe";
import { connectionLineKey } from "@/lib/network/connectionLine";
import { outageChecks } from "@/lib/network/outageChecks";
import { reportFailure } from "@/lib/sentry";
import { useLiveAnnouncement } from "@/ui/hooks/useLiveAnnouncement";

type Props = {
  failed: boolean;
  onRetry: () => void;
  /** Leaves the account the launch could not restore, as Settings' Sign out does. */
  onSignOut: () => Promise<void>;
};

/**
 * While the startup failure shows: the connection, checked at once and again while it is down,
 * by the app's own outage loop (`outageChecks`: each wait longer, none in the background, at once
 * on a return or a new link; review of #3197). Once Raylem answers again the launch is retried by
 * itself. Null until the first check; "online" there means the failure was not the connection
 * (online on the first check, on a link that did not change while it looked), and nothing is
 * retried by itself.
 */
function useStartupConnection(failed: boolean, onRetry: () => void): ConnectivityStatus | null {
  const [status, setStatus] = useState<ConnectivityStatus | null>(null);
  useEffect(() => {
    if (!failed) return;
    // Launched in the background (a push): no check runs until the app is opened, and a check then
    // finding Raylem answering is no proof the failure was not the connection (it may have come
    // back since): the launch is tried again (review of #3197).
    const away = AppState.currentState === "background";
    let first = !away;
    const checks = outageChecks(
      // The app's layout loads the probe anyway; imported here on a failed launch only, so the
      // shell itself holds no native module for the screens that draw it.
      () => import("@/lib/network/probe")
        .then(({ resolveConnectivity }) => resolveConnectivity())
        .catch((error: unknown): ConnectivityStatus => {
          reportFailure("startup_connection", error);
          return "online";
        }),
      // Online on a later check, or on a link that changed while it looked (the failure may have
      // been the old link's): sign in again (review of #3197).
      (found, relinked) => {
        if (found === "online" && (!first || relinked)) {
          onRetry();
          return false;
        }
        first = false;
        setStatus(found);
        return found !== "online";
      },
      { paused: away },
    );
    // The link back (Wi-Fi, mobile data) looks at once, by the chat socket's rule for a new link
    // (`onLinkChange`; review of #3197); marked in the background too, where it checks nothing.
    let stopped = false;
    let stopLink: (() => void) | null = null;
    void import("@/lib/network/probe").then(({ onLinkChange }) => {
      if (!stopped) stopLink = onLinkChange(() => checks.now());
    }).catch((error: unknown) => reportFailure("startup_connection", error));
    const stopAppState = onAppStateChange((state, returned) => {
      if (state === "background") checks.pause();
      else if (returned) checks.resume();
    });
    if (!away) checks.now();
    return () => {
      stopped = true;
      checks.stop();
      stopAppState();
      stopLink?.();
      setStatus(null);
    };
  }, [failed, onRetry]);
  return status;
}

/** Every line the startup failure may give as its reason. */
const STARTUP_REASON_KEYS = ["common.offline_try_again", "common.api_unreachable", "login.error_generic"] as const;

/**
 * Preserve a recoverable startup failure instead of showing a signed-out app. An offline phone
 * or a Raylem not answering is said as that (not as a sign-in problem) and retried by itself
 * once Raylem answers. Retry reads the stored sign-in again; Sign out is the way out when it
 * never comes back (a server that stays unreachable).
 */
export function AuthLoadingShell({ failed, onRetry, onSignOut }: Props) {
  const theme = useTheme();
  const { t } = useTranslation();
  const connection = useStartupConnection(failed, onRetry);
  // The sign-in's own line unless the connection is down; the longer offline line, as Retry is
  // beside it.
  const reason = connection === null
    ? null
    : t(connectionLineKey(connection, "common.offline_try_again") ?? "login.error_generic");
  // Said when it appears: iOS announces it, Android reads the live region (review of #3197).
  useLiveAnnouncement(failed ? reason : null);
  const longestReason = STARTUP_REASON_KEYS.map((key) => t(key))
    .reduce((longest, line) => (line.length > longest.length ? line : longest));
  const styles = useMemo(() => StyleSheet.create({
    shell: {
      flex: 1,
      alignItems: "center",
      justifyContent: "center",
      padding: Space.xl,
      gap: Space.md,
      backgroundColor: theme.bg,
    },
    message: { ...Type.body, color: theme.text, textAlign: "center" },
    // As tall from the start as the longest reason, laid out at the reader's text size, so Retry
    // and Sign out stay put when the reason replaces the spinner (review of #3197).
    reason: { alignSelf: "stretch" },
    placeholder: { opacity: 0 },
    over: { ...StyleSheet.absoluteFill, justifyContent: "center", alignItems: "center" },
  }), [theme]);
  const signOut = async () => {
    const confirmed = await confirmDialog({
      title: t("settings.sign_out_confirm_title"),
      message: t("settings.sign_out_confirm_body"),
      cancelLabel: t("common.cancel"),
      confirmLabel: t("settings.sign_out"),
      destructive: true,
    });
    if (!confirmed) return;
    await onSignOut().catch(() => {
      console.warn("[auth] could not clear saved credentials");
    });
  };
  return (
    <View style={styles.shell}>
      {failed ? <>
        {/* No reason until the check says one (offline, it takes seconds): the sign-in's line
            first was the wrong one, read out twice (review of #3197). */}
        <View style={styles.reason}>
          <Text
            style={[styles.message, styles.placeholder]}
            accessibilityElementsHidden
            importantForAccessibility="no-hide-descendants"
          >
            {longestReason}
          </Text>
          <View style={styles.over}>
            {reason === null
              ? <ActivityIndicator color={theme.primary} />
              : <Text accessibilityRole="alert" accessibilityLiveRegion="polite" style={styles.message}>{reason}</Text>}
          </View>
        </View>
        <Button title={t("common.retry")} onPress={onRetry} />
        <Button title={t("settings.sign_out")} variant="ghost" onPress={() => void signOut()} />
      </> : <ActivityIndicator size="large" color={theme.primary} />}
    </View>
  );
}
