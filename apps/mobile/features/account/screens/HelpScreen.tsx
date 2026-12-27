import { Text } from "react-native";
import { useTranslation } from "react-i18next";

import { SettingsGroup, SettingsLinkRow, SettingsPage } from "@/features/account/components/settingsUi";
import { useAuth } from "@/contexts/AuthContext";
import { appVersion, supportVersionText } from "@/lib/appVersion";
import { planNameKey, planOf } from "@/lib/plan";
import { config } from "@/lib/config";
import { openAllowedUrl } from "@/lib/links/schemePolicy";
import { useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";

/**
 * Settings → Help: one way to reach help, Contact support, an email to the configured
 * support address with the app's version, plan and language; a build without one says
 * so instead of opening a share sheet that reaches nobody. A tap opens the email and says
 * nothing where the phone has no mail app (owner, 2026-12-26): the address is on the row.
 */
export default function HelpScreen() {
  const { user } = useAuth();
  const { t } = useTranslation();
  const theme = useTheme();
  const app = appVersion();

  /** What support needs to know, without anything from the user's chats. */
  const reportBody = (title: string) =>
    [
      title,
      "",
      supportVersionText(app, t),
      `${t("settings.plan_label")}: ${t(planNameKey(planOf(user)))}`,
      `${t("settings.language")}: ${user?.locale ?? "en"}`,
    ].join("\n");

  const write = (email: string, titleKey: string) => {
    const title = t(titleKey);
    const subject = `${t("settings.contact_support_subject")}: ${title}`;
    const body = reportBody(title);
    const mailto = `mailto:${email}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
    void openAllowedUrl(mailto).catch(() => false);
  };

  const supportEmail = config.supportEmail;

  return (
    <SettingsPage>
      {supportEmail ? (
        <SettingsGroup>
          <SettingsLinkRow
            title={t("settings.contact_support")}
            value={supportEmail}
            onPress={() => write(supportEmail, "settings.contact_support")}
          />
        </SettingsGroup>
      ) : (
        <Text style={{ ...Type.secondary, color: theme.textSecondary }}>{t("settings.support_unavailable")}</Text>
      )}
    </SettingsPage>
  );
}
