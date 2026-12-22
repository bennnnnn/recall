import { useEffect, useMemo, useState } from "react";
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
 * slow. Retry reads the stored sign-in again; Sign out is the way out when it never comes back
 * (a server that stays unreachable, a Keychain that stays locked).
 */
export function AuthLoadingShell({ failed, onRetry, onSignOut }: Props) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), RECOVERY_DELAY_MS);
    return () => clearTimeout(timer);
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
    unset: { opacity: 0 },
  }), [theme]);
  const signOut = async () => {
    const confirmed = await confirmDialog({
      title: t("settings.sign_out_confirm_title"),
      message: t("settings.sign_out_confirm_body"),
      cancelLabel: t("common.cancel"),
      confirmLabel: t("settings.sign_out"),
      destructive: true,
    });
    // A confirmed sign-out runs even when the restore landed while the dialog was open.
    if (!confirmed || !onSignOut) return;
    await onSignOut().catch(() => {
      console.warn("[auth] could not clear saved credentials");
    });
  };
  return (
    <View style={styles.shell}>
      {failed || slow ? <>
        <Text accessibilityRole="alert" style={styles.message}>{failed ? t("login.error_generic") : t("login.slow_restore")}</Text>
        <Button title={t("common.retry")} onPress={onRetry} />
        {/* Its place is kept until a session is read: the centred line and Retry stayed put
            while the user reached for Retry (review of #3163). */}
        <View
          style={onSignOut ? undefined : styles.unset}
          pointerEvents={onSignOut ? "auto" : "none"}
          accessibilityElementsHidden={!onSignOut}
          importantForAccessibility={onSignOut ? "auto" : "no-hide-descendants"}
          testID="auth-shell-sign-out"
        >
          <Button title={t("settings.sign_out")} variant="ghost" onPress={() => void signOut()} disabled={!onSignOut} />
        </View>
      </> : <ActivityIndicator size="large" color={theme.primary} />}
    </View>
  );
}
