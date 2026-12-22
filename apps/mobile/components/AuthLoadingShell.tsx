import { useEffect, useMemo, useState } from "react";
import { ActivityIndicator, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { Button } from "@/ui/controls/Button";
import { confirmDialog } from "@/ui/overlay/dialogs";
import { Space } from "@/lib/theme/space";
import { useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import type { ConnectivityStatus } from "@/lib/network/probe";
import { reportFailure } from "@/lib/sentry";

/** How often a startup that got no answer looks for the connection again. */
const RECHECK_MS = 10_000;

type Props = {
  failed: boolean;
  onRetry: () => void;
  /** Leaves the account the launch could not restore, as Settings' Sign out does. */
  onSignOut: () => Promise<void>;
};

/**
 * While the startup failure shows: the connection, checked at once and every RECHECK_MS while
 * it is down. Once Raylem answers again the launch is retried by itself. Null until the first
 * check; "online" means the failure was not the connection, and nothing is retried by itself.
 */
function useStartupConnection(failed: boolean, onRetry: () => void): ConnectivityStatus | null {
  const [status, setStatus] = useState<ConnectivityStatus | null>(null);
  useEffect(() => {
    if (!failed) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let first = true;
    const look = async () => {
      // The app's layout loads the probe anyway; imported here on a failed launch only, so the
      // shell itself holds no native module for the screens that draw it.
      const found = await import("@/lib/network/probe")
        .then(({ resolveConnectivity }) => resolveConnectivity())
        .catch((error: unknown): ConnectivityStatus => {
          reportFailure("connection_check", error);
          return "online";
        });
      if (stopped) return;
      if (found === "online" && !first) {
        onRetry();
        return;
      }
      first = false;
      setStatus(found);
      if (found !== "online") timer = setTimeout(() => void look(), RECHECK_MS);
    };
    void look();
    return () => {
      stopped = true;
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
