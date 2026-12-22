import { useEffect, useMemo, useRef, useState } from "react";
import { ActivityIndicator, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { Button } from "@/ui/controls/Button";
import { confirmDialog } from "@/ui/overlay/dialogs";
import { Space } from "@/lib/theme/space";
import { useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";

const RECOVERY_DELAY_MS = 4_000;

type Props = {
  failed: boolean;
  onRetry: () => void;
  /** Leaves the account the launch could not restore, as Settings' Sign out does. */
  onSignOut?: () => Promise<void>;
};

/**
 * Preserve a recoverable startup failure instead of showing a signed-out app. A launch still
 * restoring after `RECOVERY_DELAY_MS` (4 s) shows the same way out, with a line saying it is
 * slow. Retry reads the stored sign-in again; Sign out, offered once a session was read, is
 * the way out when it never comes back (a server that stays unreachable).
 */
export function AuthLoadingShell({ failed, onRetry, onSignOut }: Props) {
  const [slow, setSlow] = useState(false);
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    const timer = setTimeout(() => setSlow(true), RECOVERY_DELAY_MS);
    return () => {
      mounted.current = false;
      clearTimeout(timer);
    };
  }, []);
  const theme = useTheme();
  const { t } = useTranslation();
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
    if (!confirmed || !mounted.current || !onSignOut) return;
    await onSignOut().catch(() => {
      console.warn("[auth] could not clear saved credentials");
    });
  };
  return (
    <View style={styles.shell}>
      {failed || slow ? <>
        <Text accessibilityRole="alert" style={styles.message}>{failed ? t("login.error_generic") : t("login.slow_restore")}</Text>
        <Button title={t("common.retry")} onPress={onRetry} />
        {onSignOut && <Button title={t("settings.sign_out")} variant="ghost" onPress={() => void signOut()} />}
      </> : <ActivityIndicator size="large" color={theme.primary} />}
    </View>
  );
}
