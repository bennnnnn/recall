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
import { retryDelayMs } from "@/lib/network/retryDelay";
import { reportFailure } from "@/lib/sentry";

type Props = {
  failed: boolean;
  onRetry: () => void;
  /** Leaves the account the launch could not restore, as Settings' Sign out does. */
  onSignOut: () => Promise<void>;
};

/**
 * While the startup failure shows: the connection, checked at once and again while it is down,
 * waiting longer each time (`retryDelayMs`, as the app's own connection check does: a fixed loop
 * sent phones to /health in step), and not at all in the background, checked at once on return
 * (review of #3197). Once Raylem answers again the launch is retried by itself. Null until the
 * first check; "online" means the failure was not the connection, and nothing is retried by itself.
 */
function useStartupConnection(failed: boolean, onRetry: () => void): ConnectivityStatus | null {
  const [status, setStatus] = useState<ConnectivityStatus | null>(null);
  useEffect(() => {
    if (!failed) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let first = true;
    let attempt = 0;
    // Launched in the background (a push): no check runs until the app is opened.
    let away = AppState.currentState === "background";
    let waiting = false;
    // A check on its way, and a new link while it was (`relinked`): its answer may be the old link's.
    let looking = false;
    let relinked = false;
    const look = async () => {
      waiting = false;
      looking = true;
      relinked = false;
      // The app's layout loads the probe anyway; imported here on a failed launch only, so the
      // shell itself holds no native module for the screens that draw it.
      const found = await import("@/lib/network/probe")
        .then(({ resolveConnectivity }) => resolveConnectivity())
        .catch((error: unknown): ConnectivityStatus => {
          reportFailure("startup_connection", error);
          return "online";
        });
      looking = false;
      if (stopped) return;
      // Online on a link that changed while it looked: the failure may have been the old link's,
      // so sign in again, as for any later check (review of #3197).
      if (found === "online" && (!first || relinked)) {
        onRetry();
        return;
      }
      first = false;
      setStatus(found);
      if (found === "online") return;
      waiting = true;
      if (away) return;
      // The link changed while it looked (a working Wi-Fi joined during a slow check): look again
      // at once, the backoff started over (review of #3197).
      if (relinked) {
        attempt = 0;
        void look();
      } else timer = setTimeout(() => void look(), retryDelayMs(attempt++));
    };
    // The link back (Wi-Fi, mobile data): a check waiting out its backoff looks at once, and the
    // backoff starts over, by the chat socket's rule for a new link (`onLinkChange`; review of #3197).
    let stopLink: (() => void) | null = null;
    void import("@/lib/network/probe").then(({ onLinkChange }) => {
      if (stopped) return;
      stopLink = onLinkChange(() => {
        // Marked in the background too: a check landing "online" there after the link changed
        // signs in again (review of #3197). The check itself schedules nothing while away.
        if (looking) relinked = true;
        if (away || !waiting) return;
        if (timer) clearTimeout(timer);
        timer = null;
        attempt = 0;
        void look();
      });
    }).catch((error: unknown) => reportFailure("startup_connection", error));
    const stopAppState = onAppStateChange((state) => {
      if (state === "background") {
        away = true;
        if (timer) clearTimeout(timer);
        timer = null;
      } else if (state === "active" && away) {
        away = false;
        // A return starts the backoff over, as the app's own connection check does (review of #3197).
        attempt = 0;
        if (waiting) void look();
      }
    });
    // Put off to the return, a check finding Raylem answering is no proof the failure was not the
    // connection (it may have come back since): the launch is tried again (review of #3197).
    if (away) {
      waiting = true;
      first = false;
    } else void look();
    return () => {
      stopped = true;
      stopAppState();
      stopLink?.();
      if (timer) clearTimeout(timer);
      setStatus(null);
    };
  }, [failed, onRetry]);
  return status;
}

/** The startup failure's line: the connection when it is down, else the sign-in's own. */
function startupFailureKey(status: ConnectivityStatus): string {
  if (status === "no_internet") return "common.offline_try_again";
  if (status === "api_unreachable") return "common.api_unreachable";
  return "login.error_generic";
}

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
        {connection === null
          ? <ActivityIndicator color={theme.primary} />
          : <Text accessibilityRole="alert" style={styles.message}>{t(startupFailureKey(connection))}</Text>}
        <Button title={t("common.retry")} onPress={onRetry} />
        <Button title={t("settings.sign_out")} variant="ghost" onPress={() => void signOut()} />
      </> : <ActivityIndicator size="large" color={theme.primary} />}
    </View>
  );
}
